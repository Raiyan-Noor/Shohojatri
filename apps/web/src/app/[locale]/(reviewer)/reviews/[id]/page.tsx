import { notFound } from "next/navigation";

import { ReviewWorkspace } from "@/components/reviewer/review-workspace";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("reviewWorkspace");

export default async function ReviewPage({ params }: PageProps<"/[locale]/reviews/[id]">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return <ReviewWorkspace reviewId={id} />;
}
