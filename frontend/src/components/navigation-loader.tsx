"use client";

import { useEffect, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";

export function NavigationLoader() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isLoading, setIsLoading] = useState(false);
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    // Reset loading state when route changes complete
    setIsLoading(false);
    setProgress(0);
  }, [pathname, searchParams]);

  useEffect(() => {
    // Listen for link clicks
    const handleClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      const link = target.closest("a");
      
      if (link && link.href && link.href.startsWith(window.location.origin)) {
        // Only show loader for internal navigation
        const newPath = new URL(link.href).pathname;
        if (newPath !== pathname) {
          setIsLoading(true);
          setProgress(30); // Start progress
        }
      }
    };

    // Simulate progress
    let progressInterval: NodeJS.Timeout;
    if (isLoading) {
      progressInterval = setInterval(() => {
        setProgress((prev) => {
          if (prev >= 90) return prev;
          return prev + Math.random() * 15;
        });
      }, 200);
    }

    document.addEventListener("click", handleClick);
    
    return () => {
      document.removeEventListener("click", handleClick);
      clearInterval(progressInterval);
    };
  }, [isLoading, pathname]);

  if (!isLoading) return null;

  return (
    <div
      className="fixed top-0 left-0 right-0 z-[9999] h-1 bg-[var(--primary-200)]"
      style={{ opacity: isLoading ? 1 : 0, transition: "opacity 0.3s" }}
    >
      <div
        className="h-full bg-[var(--primary-600)] transition-all duration-300 ease-out"
        style={{ width: `${Math.min(progress, 100)}%` }}
      />
    </div>
  );
}
