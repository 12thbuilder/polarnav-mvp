// shadcn/ui Switch (Radix), adapted to the PolarNav tokens.
import * as SwitchPrimitive from "@radix-ui/react-switch";
import { cn } from "../../lib/cn";

export function Switch({ className, ...props }: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root className={cn("peer inline-flex h-4 w-7 shrink-0 cursor-pointer items-center rounded-full border border-line bg-navy transition-colors data-[state=checked]:bg-mist disabled:cursor-not-allowed disabled:opacity-40", className)} {...props}>
      <SwitchPrimitive.Thumb className="block h-3 w-3 rounded-full bg-mist shadow-none transition-transform data-[state=checked]:translate-x-3 data-[state=checked]:bg-navy data-[state=unchecked]:translate-x-0.5" />
    </SwitchPrimitive.Root>
  );
}
