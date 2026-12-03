import { Suspense } from "react";
import { DecisionsPage } from "@/components/decisions/decisions-page";

export default function Page() {
  return (
    <Suspense>
      <DecisionsPage />
    </Suspense>
  );
}
