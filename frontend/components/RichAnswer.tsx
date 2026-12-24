"use client";

import React from "react";

/**
 * Lightweight, 100% XSS-safe markdown-ish renderer for LegalMind AI answers.
 * Avoids dangerouslySetInnerHTML while cleanly rendering bold, italic, inline code,
 * headings, bullet lists, numbered lists, and [Page X | ...] citation chips.
 */
function renderInline(line: string): React.ReactNode[] {
  const tokenRegex = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[Page\s+\d+[^\]]*\])/g;
  const parts = line.split(tokenRegex);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={idx} className="italic text-slate-700">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="px-1.5 py-0.5 bg-slate-200/70 text-slate-800 rounded text-[12px] font-mono"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (/^\[Page\s+\d+/.test(part)) {
      return (
        <span
          key={idx}
          className="inline-flex items-center px-1.5 py-0.5 mx-0.5 bg-indigo-50 text-indigo-700 border border-indigo-200/70 rounded text-[11px] font-medium align-baseline"
        >
          {part.slice(1, -1)}
        </span>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function cleanLegacyContent(raw: string): string {
  const trimmed = (raw || "").trim();
  // Defensive cleanup if any old response stringified a Gemini block list
  if (trimmed.startsWith("[{'type': 'text', 'text':")) {
    const m = trimmed.match(/['"]text['"]:\s*(['"])([\s\S]*?)\1,\s*['"]extras['"]/);
    if (m) {
      return m[2]
        .replace(/\\n/g, "\n")
        .replace(/\\'/g, "'")
        .replace(/\\"/g, '"');
    }
  }
  return raw;
}

export function RichAnswer({ text }: { text: string }) {
  const cleaned = cleanLegacyContent(text);
  const lines = cleaned.split(/\r?\n/);

  return (
    <div className="space-y-2 text-[13.5px] leading-relaxed text-slate-700">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return <div key={idx} className="h-1" />;

        if (line.startsWith("### ")) {
          return (
            <h4 key={idx} className="text-sm font-bold text-slate-900 pt-2">
              {renderInline(line.slice(4))}
            </h4>
          );
        }
        if (line.startsWith("## ") || line.startsWith("# ")) {
          return (
            <h3 key={idx} className="text-[15px] font-bold text-slate-900 pt-2">
              {renderInline(line.replace(/^#{1,2}\s+/, ""))}
            </h3>
          );
        }

        const bullet = line.match(/^[-*•]\s+(.*)$/);
        if (bullet) {
          return (
            <div key={idx} className="flex gap-2 pl-2">
              <span className="text-indigo-500 font-bold mt-0.5">•</span>
              <span className="flex-1">{renderInline(bullet[1])}</span>
            </div>
          );
        }

        const numbered = line.match(/^(\d+)\.\s+(.*)$/);
        if (numbered) {
          return (
            <div key={idx} className="flex gap-2 pt-1">
              <span className="text-indigo-600 font-semibold min-w-[1.25rem]">
                {numbered[1]}.
              </span>
              <span className="flex-1">{renderInline(numbered[2])}</span>
            </div>
          );
        }

        return <p key={idx}>{renderInline(line)}</p>;
      })}
    </div>
  );
}
