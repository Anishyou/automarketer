import type { Metadata } from "next";
import { ApiCalendar } from "./api-calendar";

export const metadata: Metadata = { title: "Calendar · AutoMarketer" };

export default async function CalendarPage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiCalendar brandId={(await params).id} />;
}
