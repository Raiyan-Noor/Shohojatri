import { ReviewQueue } from "@/components/reviewer/review-queue";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("reviews");

export default function ReviewsPage() {
  return <ReviewQueue />;
}
