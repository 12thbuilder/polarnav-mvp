// shadcn/ui Tooltip (Radix), adapted to the PolarNav tokens.
import * as T from "@radix-ui/react-tooltip";
export const TooltipProvider = T.Provider;
export function Tip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <T.Root delayDuration={300}>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content side="right" sideOffset={6} className="z-50 max-w-64 rounded-[var(--radius-sm)] border border-line bg-slate px-2 py-1 text-[12px] text-neutral">
          {label}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}
