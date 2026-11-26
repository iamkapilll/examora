import { notFound } from "next/navigation";
import { Activity, BookOpenCheck, FileClock, Shield, Users } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const placeholders: Record<string, { title: string; description: string; icon: typeof Users }> = {
  students: {
    title: "Student management",
    description: "Account management tools will be introduced in a later phase.",
    icon: Users,
  },
  examinations: {
    title: "Examination management",
    description: "Creating, scheduling, and publishing examinations is planned for Phase 4.",
    icon: BookOpenCheck,
  },
  "live-monitoring": {
    title: "Live monitoring",
    description: "Real-time monitoring is not available in Phase 1.",
    icon: Activity,
  },
  "proctoring-events": {
    title: "Proctoring events",
    description: "Proctoring signal workflows are planned for later phases and will support human review.",
    icon: Activity,
  },
  "human-review": {
    title: "Human review",
    description: "Review workflows will be built before any future proctoring signals are used.",
    icon: Shield,
  },
  "ml-evaluation": {
    title: "ML evaluation",
    description: "No machine-learning models or metrics are implemented in Phase 1.",
    icon: Shield,
  },
  "model-management": {
    title: "Model management",
    description: "Model lifecycle tools are reserved for a future, approved phase.",
    icon: Shield,
  },
  "audit-logs": {
    title: "Audit logs",
    description: "Administrative audit history is not available in this foundation.",
    icon: FileClock,
  },
};

export default async function AdminSectionPage({
  params,
}: {
  params: Promise<{ section: string }>;
}) {
  const { section } = await params;
  const page = placeholders[section];
  if (!page) notFound();
  const Icon = page.icon;

  return (
    <ProtectedRoute role="admin">
      <DashboardShell role="admin">
        <div className="space-y-8">
          <div>
            <p className="text-sm text-muted-foreground">Administration workspace</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight">{page.title}</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{page.description}</p>
          </div>
          <Card>
            <CardHeader>
              <div className="flex items-center gap-3">
                <span className="grid size-10 place-items-center rounded-xl bg-secondary">
                  <Icon size={18} aria-hidden="true" />
                </span>
                <div>
                  <CardTitle className="text-base">Coming in a later phase</CardTitle>
                  <p className="mt-1 text-sm text-muted-foreground">This workspace is intentionally a placeholder.</p>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <Badge variant="outline">Not implemented in Phase 1</Badge>
              <p className="mt-4 max-w-2xl text-sm leading-6 text-muted-foreground">
                No student records, examination data, monitoring feeds, model metrics, or audit
                events are fabricated here. Future proctoring signals will support human review.
              </p>
            </CardContent>
          </Card>
        </div>
      </DashboardShell>
    </ProtectedRoute>
  );
}
