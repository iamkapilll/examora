import type { UserRole } from "@/lib/api";

export function homeForRole(role: UserRole): string {
  return role === "admin" ? "/admin" : "/dashboard";
}
