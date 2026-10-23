import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { crawlPhotos } from "@/mocks/crawl";
import { profileVersions } from "@/mocks/profiles";
import { Styleguide } from "./styleguide";

export const metadata: Metadata = { title: "Styleguide · AutoMarketer" };

// Nori Kitchen as the brand components' sample.
const nori = profileVersions[brands[0].id].at(-1)!.fields;

export default function StyleguidePage() {
  return (
    <Styleguide
      brand={{
        name: nori.name.value,
        tagline: nori.tagline.value,
        logo: nori.logo.value,
        colours: nori.colours.value,
        fonts: nori.fonts.value,
        photos: crawlPhotos,
      }}
    />
  );
}
