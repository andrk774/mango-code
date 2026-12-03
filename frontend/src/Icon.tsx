export function Icon({ name, size = 20 }: { name: string; size?: number }) {
  const paths: Record<string, string> = {
    issues: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M12 7v6 M12 16v.1",
    reviews:
      "M6 8v8 M18 8c0 6-12 2-12 8 M6 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M6 16a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M18 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
    shield: "M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z M8 12l3 3 5-6",
    security: "M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z M8 12l3 3 5-6",
    checks: "M9 3h11v18H4V8 M4 4l2 2 4-4 M8 12h8 M8 17h5",
    users:
      "M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M2 21v-3a6 6 0 0 1 12 0v3 M17 3a4 4 0 0 1 0 8 M18 14a5 5 0 0 1 4 5v2",
    projects: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    tasks: "M8 4h12v16H8 M4 7h8 M4 12h8 M4 17h8",
    history: "M3 11a9 9 0 1 1 2 7 M3 4v7h7 M12 7v5l3 2",
    settings: "M4 7h16 M4 17h16 M8 4v6 M16 14v6",
    search: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15 15l6 6",
    branch:
      "M6 8v8 M18 8c0 6-12 2-12 8 M6 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M6 16a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M18 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
    code: "m8 5-7 7 7 7 M16 5l7 7-7 7 M14 3l-4 18",
    spark: "m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
    plus: "M12 5v14 M5 12h14",
    logout: "M9 4H4v16h5 M9 12h12 M17 8l4 4-4 4",
    check: "m5 12 4 4L19 6",
    lock: "M6 10h12v11H6z M8 10V6a4 4 0 0 1 8 0v4",
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name] || paths.code} />
    </svg>
  );
}
