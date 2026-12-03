import type { ReactNode } from "react";
import { LiveProvider } from "@/lib/use-live";
import { SoundProvider } from "@/lib/use-sound";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <LiveProvider>
      <SoundProvider>{children}</SoundProvider>
    </LiveProvider>
  );
}
