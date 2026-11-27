import { AdminExaminationWorkspace } from "@/components/admin-examination-workspace";

export default async function AdminExamDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AdminExaminationWorkspace section="detail" examId={id} />;
}
