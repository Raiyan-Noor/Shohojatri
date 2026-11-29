import { PanelAdmin } from "@/components/admin/panel-admin";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("adminPanel");

export default function AdminPanelPage() {
  return <PanelAdmin />;
}
