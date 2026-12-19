import type { Metadata } from "next";
import { Asset360 } from "./Asset360";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params;
  return { title: decodeURIComponent(id) };
}

export default async function AssetPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Asset360 assetId={decodeURIComponent(id)} />;
}
