import { notFound } from "next/navigation";

import { ExaminationAttemptWorkspace } from "@/components/examination-attempt-workspace";

export default async function AttemptPage({ searchParams }: { searchParams: Promise<{ attemptId?: string }> }) {
  const { attemptId } = await searchParams;
  if (!attemptId) notFound();
  return <ExaminationAttemptWorkspace attemptId={attemptId} />;
}
