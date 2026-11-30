"use client";

import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { cn } from "@/lib/utils";

export const TooltipProvider = TooltipPrimitive.Provider;

export function Tooltip({
  content,
  children,
  side = "top",
}: {
  content: React.ReactNode;
  children: React.ReactNode;
  side?: "top" | "bottom" | "left" | "right";
}) {
  return (
    <TooltipPrimitive.Provider delayDuration={200}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          {/* Radix flips the tooltip to the other side when it doesn't fit,
              but a long policy excerpt can be taller than the room on either
              side. Cap it at the space Radix measured (minus the padding kept
              from the viewport edge) and let it scroll, so it never runs off
              screen. Pointer can move onto the content, so it stays open to
              scroll. */}
          <TooltipPrimitive.Content
            side={side}
            avoidCollisions
            collisionPadding={8}
            className={cn(
              "z-50 max-w-xs overflow-y-auto rounded-md border border-gray-200 bg-white px-3 py-2",
              "max-h-[var(--radix-tooltip-content-available-height)]",
              "text-sm text-gray-700 shadow-md"
            )}
          >
            {content}
            <TooltipPrimitive.Arrow className="fill-white" />
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}
