import { StudentExamDetail } from "@/components/student-exam-detail";

export default async function ExamDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <StudentExamDetail examId={id} />;
}
