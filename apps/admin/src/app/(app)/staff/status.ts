import type { Schemas } from "@/lib/admin-api";

export const STATUS: Record<Schemas["StaffOut"]["status"], string> = {
  invited: "Invited",
  active: "Active",
  deactivated: "Deactivated",
};
