import { notFound } from "next/navigation";
import { Activity, FileClock, Shield } from "lucide-react";

import { AdminExaminationWorkspace } from "@/components/admin-examination-workspace";
import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const liveSections = {
  examinations: "exams",
  students: "students",
  "live-monitoring": "monitoring",
  monitoring: "monitoring",
  "question-bank": "question-bank",
  grading: "grading",
  results: "results",
  analytics: "analytics",
} as const;

const existingWorkspaces = {
  "audit-logs": { title: "Audit logs", description: "Administrative audit history is not part of the Phase 4 examination workflow.", icon: FileClock },
  "proctoring-events": { title: "Proctoring observations", description: "Review observations in the integrated examination monitoring and existing proctoring review workspaces.", icon: Activity },
  "human-review": { title: "Human review", description: "Review observations as cues. They do not establish misconduct and never affect academic scores automatically.", icon: Shield },
};

export default async function AdminSectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (section in liveSections) {
    const key = section as keyof typeof liveSections;
    return <AdminExaminationWorkspace section={liveSections[key]} />;
  }
  if (!(section in existingWorkspaces)) notFound();
  const page = existingWorkspaces[section as keyof typeof existingWorkspaces];
  const Icon = page.icon;
  return <ProtectedRoute role="admin"><DashboardShell role="admin"><div className="space-y-7"><div><p className="text-sm text-muted-foreground">Administration workspace</p><h1 className="mt-2 text-3xl font-semibold tracking-tight">{page.title}</h1><p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{page.description}</p></div><Card><CardHeader><CardTitle className="flex items-center gap-3 text-base"><span className="grid size-9 place-items-center rounded-lg bg-secondary"><Icon size={17} /></span>{page.title}</CardTitle></CardHeader><CardContent><Badge variant="outline">Phase 4 scope</Badge><p className="mt-4 text-sm leading-6 text-muted-foreground">Examination scoring is based on answer grading only. Proctoring observations remain separate and are available for administrator review through the monitoring and proctoring workspaces.</p></CardContent></Card></div></DashboardShell></ProtectedRoute>;
}
