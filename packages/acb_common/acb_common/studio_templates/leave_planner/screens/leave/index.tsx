import { PageHeader } from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

export default function Screen({ door }: { door: StudioDataDoor }) {
  void door;
  return <PageHeader title="Leave" description="Spike" />;
}
