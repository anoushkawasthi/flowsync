import { Suspense } from "react";
import { DecisionPage } from "@/components/decisions/decision-page";

export default function Page() {
  return (
    <Suspense>
      <DecisionPage />
    </Suspense>
  );
}
