// shadcn/ui Button, adapted to the PolarNav tokens.
import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/cn";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-[var(--radius-sm)] text-[13px] font-medium transition-colors disabled:pointer-events-none disabled:opacity-40 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-neutral text-navy hover:bg-white",
        outline: "border border-line bg-transparent text-neutral hover:bg-steel",
        ghost: "text-mist hover:bg-steel hover:text-neutral",
        subtle: "bg-steel text-neutral hover:bg-[#30434f]",
      },
      size: { default: "h-8 px-3", sm: "h-7 px-2 text-[12px]", icon: "h-8 w-8" },
    },
    defaultVariants: { variant: "default", size: "default" },
  });

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}
export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, asChild, ...props }, ref) => {
  const C = asChild ? Slot : "button";
  return <C ref={ref} className={cn(buttonVariants({ variant, size }), className)} {...props} />;
});
Button.displayName = "Button";
