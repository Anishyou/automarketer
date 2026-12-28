import type { Metadata } from "next";
import { ApiData } from "./api-data";

export const metadata: Metadata = { title: "Export and delete · AutoMarketer" };

export default function DataPage() {
  return <ApiData />;
}
