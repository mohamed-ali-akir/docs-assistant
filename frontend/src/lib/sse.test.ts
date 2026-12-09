import { describe, expect, it } from "vitest";

import { SseParser, splitCitations } from "./sse";

describe("SseParser", () => {
  it("rebuilds events split across network chunks", () => {
    const parser = new SseParser();
    expect(parser.push('event: token\ndata: {"text":"Hel')).toEqual([]);
    expect(parser.push('lo"}\n\nevent: done\ndata: {}\n\n')).toEqual([
      { event: "token", data: '{"text":"Hello"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("accepts CRLF line endings", () => {
    expect(new SseParser().push("event: token\r\ndata: 1\r\n\r\n")).toEqual([
      { event: "token", data: "1" },
    ]);
  });
});

describe("splitCitations", () => {
  it("separates text and citation markers", () => {
    expect(splitCitations("30 days [1]. Credit [2][3].")).toEqual([
      { kind: "text", text: "30 days " },
      { kind: "cite", n: 1 },
      { kind: "text", text: ". Credit " },
      { kind: "cite", n: 2 },
      { kind: "cite", n: 3 },
      { kind: "text", text: "." },
    ]);
  });

  it("leaves text without markers untouched", () => {
    expect(splitCitations("No source.")).toEqual([{ kind: "text", text: "No source." }]);
  });
});
