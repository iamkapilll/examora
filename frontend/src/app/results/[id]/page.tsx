import { StudentResultsPage } from "@/components/student-results-page";

export default async function ResultDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <StudentResultsPage resultId={id} />;
}
