import { CounsellingAdmin } from "@/components/admin/counselling-admin";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("adminCounselling");

export default function AdminCounsellingPage() {
  return <CounsellingAdmin />;
}
