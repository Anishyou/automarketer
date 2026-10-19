import type { Metadata } from "next";
import { Styleguide } from "./styleguide";

export const metadata: Metadata = { title: "Styleguide · AutoMarketer" };

export default function StyleguidePage() {
  return <Styleguide />;
}
