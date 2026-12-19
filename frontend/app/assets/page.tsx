import type { Metadata } from "next";
import { Suspense } from "react";
import { AssetsView } from "./AssetsView";

export const metadata: Metadata = { title: "Assets" };

export default function AssetsPage() {
  return (
    <Suspense>
      <AssetsView />
    </Suspense>
  );
}
