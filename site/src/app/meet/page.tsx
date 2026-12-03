import { Suspense } from "react";
import { MeetPage } from "@/components/call/meet-page";

export default function Page() {
  return (
    <Suspense>
      <MeetPage />
    </Suspense>
  );
}
