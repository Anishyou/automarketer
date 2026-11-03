import { redirect } from "next/navigation";

// The session gate on /brands decides between the app and sign in.
export default function Home() {
  redirect("/brands");
}
