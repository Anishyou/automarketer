"""What AI does with library photos: alt text from the photo (FR-C3) and improved versions
(FR-C4)."""

import io
import json
import uuid
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.assets import Asset
from app.providers.image.fake import FakeImageProvider
from app.providers.moderation.fake import FakeModerationProvider
from app.providers.registry import ProviderRegistry, Route
from app.providers.storage.keys import asset_key
from app.providers.storage.local import LocalDiskStorage
from app.providers.text.base import ProviderError
from app.providers.text.fake import FakeTextProvider
from app.services import asset_ai, assets
from app.workers.handlers import asset_alt_text, asset_improve
from tests.conftest import Committed
from tests.helpers import as_, client_for, job_row, make_app, make_worker, sql
from tests.integration.test_assets_api import MP4, jpeg, png
from tests.integration.test_brand_profile import profile, seed
from tests.integration.test_crawl_job import make_brand

LEFT = {"x": 0, "y": 0, "width": 0.5, "height": 1}


class Lab:
    def __init__(self, c: Committed, client: AsyncClient, root: Path) -> None:
        self.c, self.client = c, client
        self.storage = LocalDiskStorage(root, b"k" * 32)
        self.text = FakeTextProvider()
        self.images = FakeImageProvider()
        self.brand_id: uuid.UUID
        self.token: str

    async def req(self, method: str, path: str, **kw: Any) -> Response:
        return await self.client.request(method, path, headers=as_(self.token), **kw)

    async def upload(self, data: bytes, name: str = "a.jpg", **form: str) -> dict[str, Any]:
        r = await self.req(
            "POST",
            f"/v1/brands/{self.brand_id}/assets",
            files={"file": (name, data, "image/jpeg")},
            data=form,
        )
        assert r.status_code == 201, r.text
        body: dict[str, Any] = r.json()
        return body

    async def work(self) -> bool:
        registry = ProviderRegistry(
            self.c.engine,
            text_providers={"fake": self.text},
            default=Route("fake", "fake"),
            image_providers={"fake": self.images},
            image_route=Route("fake", "fake"),
            moderation=FakeModerationProvider(),
        )
        handlers = {
            "asset_alt_text": partial(asset_alt_text.run, registry=registry, storage=self.storage),
            "asset_improve": partial(asset_improve.run, registry=registry, storage=self.storage),
        }
        return bool(await make_worker(self.c.engine, handlers=handlers).run_once())

    async def improve(self, asset_id: str, **body: Any) -> Response:
        body = {"instruction": "Make the light warmer", **body}
        return await self.req("POST", f"/v1/assets/{asset_id}/improve", json=body)

    async def improved(self, asset_id: str, **body: Any) -> dict[str, Any]:
        """The new version, after its job ran."""
        r = await self.improve(asset_id, **body)
        assert r.status_code == 202, r.text
        await self.work()
        job = await job_row(self.c.engine, uuid.UUID(r.json()["job_id"]))
        assert job["status"] == "succeeded", job["error"]
        found: dict[str, Any] = (
            await self.req("GET", f"/v1/assets/{job['result']['asset_id']}")
        ).json()
        return found

    async def pixels(self, body: dict[str, Any]) -> Image.Image:
        ext = {"image/jpeg": "jpg", "image/png": "png"}[body["content_type"]]
        key = asset_key(self.c.workspace_id, self.brand_id, uuid.UUID(body["id"]), ext)
        return Image.open(io.BytesIO(await self.storage.get(key))).convert("RGB")

    async def alt(self, asset_id: str) -> str:
        return str((await self.req("GET", f"/v1/assets/{asset_id}")).json()["alt_text"])


@pytest.fixture
async def lab(committed: Committed, tmp_path: Path) -> AsyncIterator[Lab]:
    app = make_app(
        database_url=committed.engine.url.render_as_string(hide_password=False),
        storage_local_root=tmp_path,
    )
    async with client_for(app) as client:
        found = Lab(committed, client, tmp_path)
        found.brand_id = await make_brand(
            committed.engine, committed.workspace_id, "https://nori.example/"
        )
        found.token = await committed.sign_in("editor")
        yield found


async def quiet(lab: Lab) -> None:
    """No alt text jobs waiting, so the next job run is the one under test."""
    await sql(lab.c.engine, "DELETE FROM jobs WHERE type = 'asset_alt_text'")


class TestAltText:
    async def test_fr_c3_an_uploaded_photo_gets_alt_text_from_the_photo(self, lab: Lab) -> None:
        await seed(lab.c, lab.brand_id, profile(languages=["de"]))
        photo = await lab.upload(jpeg())
        assert await lab.work()
        assert await lab.alt(photo["id"]) == "A bowl of ramen on a wooden counter"
        (call,) = lab.text.calls
        with Image.open(io.BytesIO(call["image"])) as sent:
            assert (sent.format, sent.size) == ("JPEG", (1024, 512))
        assert call["prompt"] == "Language: de"
        assert not await lab.work()  # its thumbnail and crops need none

    async def test_fr_c3_what_someone_wrote_stays(self, lab: Lab) -> None:
        photo = await lab.upload(jpeg())
        await lab.req("PATCH", f"/v1/assets/{photo['id']}", json={"alt_text": "Our counter"})
        assert await lab.work()
        assert (await lab.alt(photo["id"]), lab.text.calls) == ("Our counter", [])

    async def test_fr_c3_logos_and_videos_get_no_job(self, lab: Lab) -> None:
        await lab.upload(png(), logo="true")
        await lab.upload(MP4, "a.mp4")
        assert not await lab.work()

    async def test_fr_c3_a_failure_leaves_it_empty_and_is_tried_again(self, lab: Lab) -> None:
        photo = await lab.upload(jpeg())
        lab.text.script.append(ProviderError("http_500", retryable=True))
        assert await lab.work()
        assert await lab.alt(photo["id"]) == ""
        await sql(lab.c.engine, "UPDATE jobs SET run_after = now()")
        assert await lab.work()
        assert await lab.alt(photo["id"])

    async def test_fr_c3_an_alt_text_with_control_characters_is_refused(self, lab: Lab) -> None:
        photo = await lab.upload(jpeg())
        lab.text.script.extend([json.dumps({"alt_text": "a\x00b"})] * 2)
        assert await lab.work()
        assert await lab.alt(photo["id"]) == ""


class TestImprove:
    async def test_fr_c4_an_instruction_makes_a_new_version(self, lab: Lab) -> None:
        photo = await lab.upload(jpeg(800, 1000))
        await lab.req("PATCH", f"/v1/assets/{photo['id']}", json={"tags": ["dish"]})
        await quiet(lab)
        new = await lab.improved(photo["id"])
        assert (new["version_of"], new["parent_id"], new["source"]) == (
            photo["id"],
            None,
            "generated",
        )
        assert (new["name"], new["tags"], new["alt_text"]) == ("a.jpg", ["dish"], "")
        assert {d["variant"] for d in new["derived"]} == {
            "thumbnail", "1:1", "4:5", "9:16", "16:9",
        }  # fmt: skip
        (call,) = lab.images.calls
        assert call["prompt"].startswith("Edit this photo: Make the light warmer.")
        assert (call["size"], call["mask"]) == ((1232, 1536), None)
        assert all(side % 16 == 0 for side in call["size"])
        async with AsyncSession(lab.c.engine) as db:
            row = await db.scalar(select(Asset).where(Asset.id == uuid.UUID(new["id"])))
        assert row is not None
        assert (row.prompt_used, row.provider, row.model) == (call["prompt"], "fake", "fake")
        assert row.created_by is not None

        # It gets its own alt text, and a version of a version still names the first photo.
        assert await lab.work()
        assert await lab.alt(new["id"])
        assert (await lab.improved(new["id"]))["version_of"] == photo["id"]

        # The original is untouched and can go without its versions.
        assert (await lab.req("DELETE", f"/v1/assets/{photo['id']}")).status_code == 204
        assert (await lab.req("GET", f"/v1/assets/{new['id']}")).status_code == 200

    async def test_fr_c4_only_the_masked_area_changes(self, lab: Lab) -> None:
        photo = await lab.upload(png(1536, 768, "white"))
        await quiet(lab)
        new = await lab.pixels(await lab.improved(photo["id"], area=LEFT))
        (call,) = lab.images.calls
        with Image.open(io.BytesIO(call["mask"])) as mask:
            assert mask.size == call["size"] == (1536, 768)
            assert mask.getpixel((10, 10)) == (0, 0, 0, 0)
            assert mask.getpixel((1500, 10)) == (0, 0, 0, 255)
        assert new.getpixel((300, 300)) != (255, 255, 255)
        # The fake tints everything; not one pixel beyond the area took it.
        assert new.crop((768, 0, 1536, 768)).getextrema() == ((255, 255),) * 3

    @pytest.mark.parametrize("side", [0.05, 0.5])
    def test_fr_c4_an_edit_fades_out_before_the_edges_of_its_area(self, side: float) -> None:
        size = (1536, 512)
        area = asset_ai.Area(x=0.25, y=0.25, width=side, height=side)
        x0, y0, x1, y1 = area.box(size)
        shown = asset_ai._feathered(size, area)
        assert max(shown.crop((x0, y0, x1, y1)).getdata()) > 200
        shown.paste(0, (x0, y0, x1, y1))
        assert shown.getextrema() == (0, 0)

    @pytest.mark.parametrize("ending", ["deleted", "ai_off"])
    async def test_fr_c4_a_photo_deleted_during_the_edit_gets_no_version(
        self, lab: Lab, monkeypatch: pytest.MonkeyPatch, ending: str
    ) -> None:
        photo = await lab.upload(png())
        await quiet(lab)
        edit = lab.images.edit

        async def slow(**kw: Any) -> Any:
            if ending == "deleted":
                await lab.req("DELETE", f"/v1/assets/{photo['id']}")
            else:
                await sql(lab.c.engine, "UPDATE workspaces SET ai_images = 'never'")
            return await edit(**kw)

        monkeypatch.setattr(lab.images, "edit", slow)
        r = await lab.improve(photo["id"])
        await lab.work()
        job = await job_row(lab.c.engine, uuid.UUID(r.json()["job_id"]))
        assert (job["status"], job["result"]) == ("succeeded", {"outcome": "skipped"})
        async with AsyncSession(lab.c.engine) as db:
            made = await db.scalar(select(Asset.id).where(Asset.version_of.is_not(None)))
        assert made is None

    async def test_fr_c4_what_cannot_be_improved_is_refused(self, lab: Lab) -> None:
        logo = await lab.upload(png(), logo="true")
        narrow = await lab.upload(png(400, 100))
        photo = await lab.upload(png(400, 300))
        for asset_id, code in (
            (logo["id"], "not_a_photo"),
            (photo["derived"][0]["id"], "not_a_photo"),
            (narrow["id"], "image_too_narrow"),
        ):
            r = await lab.improve(asset_id)
            assert (r.status_code, r.json()["error"]["code"]) == (422, code)
        assert (await lab.improve(photo["id"])).status_code == 202
        r = await lab.improve(photo["id"])
        assert (r.status_code, r.json()["error"]["code"]) == (409, "improve_running")
        await sql(lab.c.engine, "DELETE FROM jobs")
        await sql(lab.c.engine, "UPDATE workspaces SET ai_images = 'never'")
        r = await lab.improve(photo["id"])
        assert (r.status_code, r.json()["error"]["code"]) == (409, "ai_images_off")
        lab.token = await lab.c.sign_in("viewer")
        assert (await lab.improve(photo["id"])).status_code == 403

    @pytest.mark.parametrize(
        "body",
        [
            {"instruction": " a "},
            {"instruction": "x" * 501},
            {"instruction": "warm\x00er"},
            {"area": {**LEFT, "x": 1}},
            {"area": {**LEFT, "width": 0.01}},
            {"area": {**LEFT, "x": -0.1}},
            {"extra": 1},
        ],
    )
    async def test_fr_c4_a_bad_request_is_422(self, lab: Lab, body: dict[str, Any]) -> None:
        photo = await lab.upload(png())
        assert (await lab.improve(photo["id"], **body)).status_code == 422

    async def test_fr_c4_a_failed_edit_is_final_and_stores_nothing(self, lab: Lab) -> None:
        photo = await lab.upload(png())
        await quiet(lab)
        lab.images.script.append(ProviderError("http_500", retryable=True))
        r = await lab.improve(photo["id"])
        await lab.work()
        assert (await job_row(lab.c.engine, uuid.UUID(r.json()["job_id"])))["status"] == "dead"
        listed = (await lab.req("GET", f"/v1/brands/{lab.brand_id}/assets")).json()["items"]
        assert [a["id"] for a in listed] == [photo["id"]]

    async def test_fr_c4_a_version_keeps_the_rights_of_a_website_photo(self, lab: Lab) -> None:
        photo = await lab.upload(png())
        await sql(
            lab.c.engine,
            "UPDATE assets SET source = 'crawled', origin_url = 'https://nori.example/a.jpg', "
            "rights_confirmed_at = now()",
        )
        await quiet(lab)
        new = await lab.improved(photo["id"])
        assert new["origin_url"] == "https://nori.example/a.jpg"
        assert new["rights_confirmed_at"] is not None


@pytest.mark.parametrize(
    ("value", "ok"), [("Our counter", True), (" ", False), ("x" * 251, False), ("a\nb", False)]
)
def test_fr_c3_which_alt_texts_a_post_takes(value: str, ok: bool) -> None:
    assert assets.alt_text_ok(value) is ok
