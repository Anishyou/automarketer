"""The script, the template and the preview of a slideshow video (FR-F3, FR-F7), and rendering it
again from a reviewer's changes."""

import io
import json
import uuid
from typing import Any

import pytest
from PIL import Image

from app.providers.text.base import ProviderError
from app.providers.video.base import SIZES, SlideshowSpec
from app.providers.video.ffmpeg import FfmpegSlideshowProvider
from app.providers.video.templates import templates
from tests.helpers import sql
from tests.integration.test_calendar import Env, rows
from tests.integration.test_post_generation import png
from tests.integration.test_review import approve, call, code, edit, events, ig
from tests.integration.test_video_render import (
    VRig,
    env,
    needs_ffprobe,
    photos,
    post_of,
    ready,
    render,
    scene_ids,
    variant_of,
    videos,
    vr,
    write,
)

__all__ = ["env", "vr"]


async def made(env: Env, vr: VRig, n: int = 6) -> tuple[uuid.UUID, list[tuple[uuid.UUID, bytes]]]:
    """A post in review with its video, and the brand's photos."""
    await ready(env)
    ps = await photos(env, vr, n)
    post = await write(env, vr)
    row = await render(env, vr)
    assert row["result"]["outcome"] == "rendered", row["error"]
    return post, ps


async def script(env: Env, post: uuid.UUID) -> dict[str, Any]:
    r = await call(env, "GET", f"/v1/posts/{post}/video")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def again(env: Env, post: uuid.UUID, version: int = 1, **changes: Any) -> Any:
    now = await script(env, post)
    scenes = [{k: s[k] for k in ("asset_id", "caption", "voice_over")} for s in now["scenes"]]
    body = {"base_version": version, "template": now["template"], "scenes": scenes, **changes}
    return await call(env, "POST", f"/v1/posts/{post}/video", body)


class TestFR_F3:
    async def test_fr_f3_the_model_writes_a_scene_per_photo(self, env: Env, vr: VRig) -> None:
        post, ps = await made(env, vr, 3)
        (spec,) = vr.video.specs
        assert len(spec.scenes) == 5  # three photos, two of them twice, never in a row
        assert len(scene_ids(spec, ps)) == 3
        assert all(a.image != b.image for a, b in zip(spec.scenes, spec.scenes[1:], strict=False))
        out = await script(env, post)
        assert [s["caption"] for s in out["scenes"]] == [s.caption for s in spec.scenes]
        assert all(len(s["caption"].split()) <= 12 and s["voice_over"] for s in out["scenes"])
        assert (out["platform"], out["aspect"], out["template"]) == ("instagram", "9:16", "clean")
        (sent,) = [c for c in vr.text.calls if c["output"] == "VideoScript"]
        data = json.loads(sent["prompt"].split("\n", 1)[1])
        assert [p["scene"] for p in data["photos"]] == [1, 2, 3, 4, 5]
        assert data["caption"] == (await variant_of(env, post))["text"]

    async def test_fr_f3_without_a_script_the_video_has_no_text(self, env: Env, vr: VRig) -> None:
        await ready(env)
        await photos(env, vr, 4)
        await write(env, vr)
        vr.text.script.extend(ProviderError("refused", retryable=False) for _ in range(2))
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered"
        assert [s.caption for s in vr.video.specs[0].scenes] == [None] * 4

    async def test_fr_e5_the_text_on_the_screen_is_checked(self, env: Env, vr: VRig) -> None:
        await ready(env)
        await photos(env, vr, 4)
        post = await write(env, vr)
        await sql(env.c.engine, "UPDATE workspaces SET banned_words = '[\"patience\"]'")
        await render(env, vr)
        flags = (await variant_of(env, post))["review_flags"]
        assert ("block", "banned_word") in {(f["level"], f["code"]) for f in flags}


class TestFR_F7:
    def test_fr_f7_three_templates_the_default_first(self) -> None:
        assert list(templates()) == ["clean", "bold", "story"]

    @needs_ffprobe
    @pytest.mark.parametrize("name", ["clean", "bold", "story"])
    async def test_fr_f7_each_template_renders(self, name: str) -> None:
        class Control:
            async def set_progress(self, pct: int) -> None: ...

            async def raise_if_cancelled(self) -> None: ...

        spec = SlideshowSpec(
            aspect="1:1",
            scenes=[
                {"image": png("red"), "duration_s": 2, "caption": "One bowl at a time."},
                {"image": png("blue"), "duration_s": 2, "caption": None},
            ],
            title="Nori",
            template=templates()[name],
            colour="#1F3A2E",
        )
        out = await FfmpegSlideshowProvider().render(spec, Control())
        assert (out.width, out.height) == SIZES["1:1"]

    async def test_fr_f7_a_frame_shows_the_scene_before_the_render(
        self, env: Env, vr: VRig
    ) -> None:
        post, ps = await made(env, vr)
        env.client._transport.app.state.storage = vr.storage  # type: ignore[attr-defined]
        frames = set()
        for name in templates():
            body = {"template": name, "scene": {"asset_id": str(ps[0][0]), "caption": "Hello."}}
            r = await call(env, "POST", f"/v1/posts/{post}/video/preview", body)
            assert (r.status_code, r.headers["content-type"]) == (200, "image/png"), r.text
            assert Image.open(io.BytesIO(r.content)).size == (540, 960)
            frames.add(r.content)
        assert len(frames) == 3
        assert len(vr.video.specs) == 1  # nothing was rendered
        body["scene"]["asset_id"] = str(uuid.uuid4())  # type: ignore[index]
        r = await call(env, "POST", f"/v1/posts/{post}/video/preview", body)
        assert code(r) == (422, "asset_not_usable")


class TestAgain:
    async def test_fr_f7_a_reviewers_script_is_rendered_and_replaces_the_video(
        self, env: Env, vr: VRig
    ) -> None:
        post, ps = await made(env, vr)
        (old,) = await videos(env)
        spare = ps[0][0]  # the photo the video doesn't show
        scenes = [
            {"asset_id": str(spare), "caption": "New first words."},
            {"asset_id": str(ps[5][0]), "caption": "  "},
            {"asset_id": str(spare), "caption": "Same photo, other words."},
        ]
        r = await again(env, post, template="bold", scenes=scenes)
        assert (r.status_code, r.json()["status"]) == (202, "generating"), r.text
        assert (await variant_of(env, post))["asset_id"] == old["id"]  # until the new one is ready
        row = await render(env, vr)
        assert row["result"]["outcome"] == "rendered", row["error"]
        spec = vr.video.specs[-1]
        assert (spec.template.id, len(spec.scenes)) == ("bold", 3)
        assert [s.caption for s in spec.scenes] == [
            "New first words.",
            None,
            "Same photo, other words.",
        ]
        assert [c["output"] for c in vr.text.calls].count("VideoScript") == 1
        (new,) = await videos(env)
        v = await variant_of(env, post)
        assert v["asset_id"] == new["id"] != old["id"]
        assert v["visual_reason"] == "Slideshow video of 2 real photos."
        (event,) = await events(env, post)
        assert (event["kind"], event["diff"][0]["field"]) == ("edit", "video")
        assert (await approve(env, post, 2)).status_code == 200

        # The next video of the brand keeps the style.
        await write(env, vr, days=5)
        await render(env, vr)
        assert vr.video.specs[-1].template.id == "bold"

    async def test_fr_f7_a_failed_render_keeps_the_earlier_video(self, env: Env, vr: VRig) -> None:
        async def broken(spec: SlideshowSpec, control: Any) -> None:
            raise ProviderError("ffmpeg_failed", retryable=False)

        post, _ = await made(env, vr)
        (old,) = await videos(env)
        assert (await again(env, post, template="story")).status_code == 202
        vr.video.hook = broken
        row = await render(env, vr)
        assert row["result"] == {"outcome": "fallback", "code": "render_failed"}
        v = await variant_of(env, post)
        assert v["asset_id"] == old["id"]
        assert v["visual_reason"] == ("The new video couldn't be made, so this is the earlier one.")
        assert (await post_of(env, post))["status"] == "needs_review"
        assert (await script(env, post))["template"] == "clean"

    async def test_fr_f7_a_failed_render_still_checks_an_edit_made_before_it(
        self, env: Env, vr: VRig
    ) -> None:
        async def broken(spec: SlideshowSpec, control: Any) -> None:
            raise ProviderError("ffmpeg_failed", retryable=False)

        post, _ = await made(env, vr)
        assert (await edit(env, post, ig(text="Other words."))).is_success  # its check waits
        assert (await again(env, post, version=2)).status_code == 202
        vr.video.hook = broken
        assert (await render(env, vr))["result"]["code"] == "render_failed"
        assert code(await approve(env, post, 3)) == (409, "post_blocked")
        waits = (await post_of(env, post))["pending_job_id"]
        (job,) = await rows(env.c.engine, "SELECT * FROM jobs WHERE id = :i", i=waits)
        assert (job["type"], job["status"]) == ("review_check", "queued")
        assert job["payload"] == {"post_id": str(post), "version": 3}

    async def test_fr_f7_a_photo_deleted_meanwhile_never_shortens_the_video(
        self, env: Env, vr: VRig
    ) -> None:
        post, ps = await made(env, vr)
        now = await script(env, post)
        spare = {"asset_id": str(ps[0][0]), "caption": "Spare."}  # not in the earlier video
        scenes = [{k: s[k] for k in ("asset_id", "caption")} for s in now["scenes"]] + [spare]
        assert (await again(env, post, scenes=scenes)).status_code == 202
        await sql(env.c.engine, "UPDATE assets SET deleted_at = now() WHERE id = :i", i=ps[0][0])
        assert (await render(env, vr))["result"]["code"] == "photo_unusable"
        v = await variant_of(env, post)
        assert v["visual_reason"] == (
            "One of the photos couldn't be used, so this is the earlier video."
        )

    async def test_fr_a3_a_viewer_sees_the_video_and_cannot_change_it(
        self, env: Env, vr: VRig
    ) -> None:
        post, ps = await made(env, vr)
        env.client._transport.app.state.storage = vr.storage  # type: ignore[attr-defined]
        env.token = await env.c.sign_in("viewer")
        await script(env, post)
        body = {"template": "bold", "scene": {"asset_id": str(ps[0][0]), "caption": "Hello."}}
        r = await call(env, "POST", f"/v1/posts/{post}/video/preview", body)
        assert r.status_code == 200, r.text
        assert code(await again(env, post)) == (403, "forbidden")

    async def test_fr_f8_try_again_renders_the_same_script(self, env: Env, vr: VRig) -> None:
        post, _ = await made(env, vr)
        await again(env, post, template="story")
        await sql(env.c.engine, "UPDATE jobs SET status = 'dead' WHERE status = 'queued'")
        r = await call(env, "POST", f"/v1/posts/{post}/retry")
        assert r.status_code == 200, r.text
        await render(env, vr)
        assert vr.video.specs[-1].template.id == "story"

    async def test_fr_f7_refusals(self, env: Env, vr: VRig) -> None:
        post, ps = await made(env, vr)
        now = await script(env, post)
        one = {"asset_id": now["scenes"][0]["asset_id"], "caption": "Words."}
        assert (await again(env, post, scenes=[one] * 2)).status_code == 422
        assert (await again(env, post, scenes=[one] * 9)).status_code == 422
        assert (await again(env, post, template="nope")).status_code == 422
        long = {**one, "caption": " ".join(["word"] * 13)}
        assert (await again(env, post, scenes=[one, one, long])).status_code == 422
        other = {**one, "asset_id": str(uuid.uuid4())}
        r = await again(env, post, scenes=[one, one, other])
        assert code(r) == (422, "asset_not_usable")
        await sql(
            env.c.engine,
            "UPDATE assets SET source = 'generated' , prompt_used = 'x',"
            " provider = 'fake', model = 'fake' WHERE id = :i",
            i=ps[0][0],
        )
        r = await again(env, post, scenes=[one, one, {**one, "asset_id": str(ps[0][0])}])
        assert code(r) == (422, "asset_not_usable")
        assert code(await again(env, post, version=2)) == (409, "post_version_conflict")
        assert (await edit(env, post, ig(asset_id=str(ps[1][0]), alt_text="A bowl."))).is_success
        r = await call(env, "GET", f"/v1/posts/{post}/video")
        assert code(r) == (409, "not_a_video")

    async def test_fr_f3_a_video_from_before_scripts_can_be_changed(
        self, env: Env, vr: VRig
    ) -> None:
        post, ps = await made(env, vr)
        ids = [str(i) for i, _ in ps[:3]]
        await sql(
            env.c.engine,
            "UPDATE assets SET prompt_used = :p WHERE type = 'video'",
            p=json.dumps(ids),
        )
        out = await script(env, post)
        assert [(s["asset_id"], s["caption"]) for s in out["scenes"]] == [(i, None) for i in ids]
        assert (await again(env, post)).status_code == 202


async def test_fr_g6_the_email_says_what_the_video_says(env: Env, vr: VRig) -> None:
    from app.domain.assets import Asset
    from app.providers.publishers.base import Media
    from app.services.approval.links import video_note

    await made(env, vr)
    (row,) = await rows(env.c.engine, "SELECT * FROM assets WHERE type = 'video'")
    note = video_note(Asset(**row), Media("k", "video/mp4", "mp4", 1, 1, 1))
    assert note is not None
    assert note.startswith("Slideshow video of 5 photos. On screen: “This pot never sleeps.”")
