import type { Metadata } from "next";
import { brandCovers } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { conflictVersion, profileDrafts, profileVersions } from "@/mocks/profiles";
import { user } from "@/mocks/users";
import { voices } from "@/mocks/voices";
import NotDesignedYet from "../../../[...slug]/page";
import { ProfileEditor } from "./profile-editor";

export const metadata: Metadata = { title: "Brand profile · AutoMarketer" };

export default async function ProfilePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return (
    <ProfileEditor
      brand={brand}
      photos={brandCovers(id)}
      versions={profileVersions[id]}
      draft={profileDrafts[id] ?? null}
      conflict={conflictVersion.brandId === id ? conflictVersion : null}
      voice={
        voices[id] ?? { connected: false, example: null, learnedAt: null, reading: null, posts: [] }
      }
      userName={user.name}
      now={NOW}
    />
  );
}
