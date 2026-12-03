import { brand } from "@buildberry/contracts";
import type { Metadata } from "next";
import { Tour } from "@/components/tour/tour";
import "./tour.css";

export const metadata: Metadata = { title: `${brand.product.name}: what it does` };

export default function Page() {
  return <Tour />;
}
