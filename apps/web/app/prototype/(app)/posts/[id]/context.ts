import { brands } from "@/mocks/brands";
import { posts } from "@/mocks/posts";
import { socialAccounts } from "@/mocks/social-accounts";

// A post with its brand and the account name it posts as on each platform.
export function postContext(id: string) {
  const post = posts.find((p) => p.id === id);
  const brand = post && brands.find((b) => b.id === post.brandId);
  if (!post || !brand) return null;
  const handles = Object.fromEntries(
    post.platforms.map((pl) => [
      pl,
      socialAccounts.find((a) => a.brandId === brand.id && a.platform === pl)?.handle ?? brand.name,
    ]),
  );
  return { post, brand, handles };
}
