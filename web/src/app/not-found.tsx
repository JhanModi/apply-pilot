import Link from "next/link";
import { Empty } from "@/components/bits";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <Empty
      title="This page doesn't exist"
      action={
        <Button asChild size="sm">
          <Link href="/">Go to the overview</Link>
        </Button>
      }
    >
      Check the address, or start from the overview.
    </Empty>
  );
}
