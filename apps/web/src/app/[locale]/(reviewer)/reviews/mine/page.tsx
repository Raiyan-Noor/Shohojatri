import { MyReviews } from "@/components/reviewer/review-queue";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("myReviews");

export default function MyReviewsPage() {
  return <MyReviews />;
}
