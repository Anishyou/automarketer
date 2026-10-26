import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { NOW } from "@/mocks/now";
import { posts } from "@/mocks/posts";
import NotDesignedYet from "../../../[...slug]/page";
import { CalendarScreen } from "./calendar-screen";

export const metadata: Metadata = { title: "Calendar · AutoMarketer" };

export default async function CalendarPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const brand = brands.find((b) => b.id === id);
  if (!brand) return <NotDesignedYet />;
  return <CalendarScreen brand={brand} posts={posts.filter((p) => p.brandId === id)} now={NOW} />;
}
