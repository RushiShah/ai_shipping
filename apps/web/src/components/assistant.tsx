"use client";

import Link from "next/link";
import { useState } from "react";

import { useAction } from "@/components/form";
import { ErrorState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Message = Schemas["MessageOut"];

const PATHS: Record<Schemas["LinkOut"]["type"], (id: string) => string> = {
  shipment: (id) => `/shipments/${id}`,
  invoice: (id) => `/invoices/${id}`,
  document: (id) => `/documents/${id}`,
  carrier: (id) => `/carriers/${id}`,
  exception: (id) => `/exceptions/${id}`,
  article: (id) => `/knowledge/${id}`,
};

/** A question box over the records. Every line says what kind of statement it is. */
export function Assistant() {
  const [conversation, setConversation] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const { busy, run, status } = useAction();
  const past = useLoad<Schemas["Page_ConversationOut_"]>("/assistant/conversations", {
    page_size: 20,
  });

  function ask(text: string) {
    void run(async () => {
      const reply = await api<Schemas["AskOut"]>("/assistant/ask", {
        method: "POST",
        body: { question: text, conversation_id: conversation },
      });
      const asked: Message = {
        ...reply.message,
        id: `q-${reply.message.id}`,
        role: "user",
        text,
        answer: null,
        trace: [],
      };
      setMessages((all) => [...all, asked, reply.message]);
      setConversation(reply.conversation_id);
      setQuestion("");
      past.reload();
    }, "Answered");
  }

  function open(id: string) {
    void run(async () => {
      const found = await api<Schemas["ConversationDetail"]>(`/assistant/conversations/${id}`);
      setConversation(found.id);
      setMessages(found.messages);
    }, "Opened");
  }

  function forget(id: string) {
    void run(async () => {
      await api(`/assistant/conversations/${id}`, { method: "DELETE" });
      if (id === conversation) start();
      past.reload();
    }, "Deleted");
  }

  function start() {
    setConversation(null);
    setMessages([]);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_16rem]">
      <div className="flex min-w-0 flex-col gap-4">
        <ol aria-label="Conversation" className="flex flex-col gap-4">
          {messages.map((message) =>
            message.role === "user" ? (
              <li key={message.id} className="self-end rounded bg-muted p-3 text-sm">
                {message.text}
              </li>
            ) : (
              <li key={message.id}>
                <Answer message={message} onSuggestion={setQuestion} />
              </li>
            ),
          )}
        </ol>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
        >
          <Input
            aria-label="Your question"
            placeholder="Ask about shipments, carriers, costs or invoices"
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <Button type="submit" disabled={busy || !question.trim()}>
            Ask
          </Button>
        </form>
        {status}
      </div>
      <aside className="flex flex-col gap-2 text-sm">
        <Button variant="outline" size="sm" onClick={start}>
          New conversation
        </Button>
        {past.error && <ErrorState error={past.error} retry={past.reload} />}
        <ul aria-label="Earlier conversations" className="flex flex-col gap-1">
          {past.data?.items.map((item) => (
            <li key={item.id} className="flex items-center gap-1">
              <button
                type="button"
                className="min-w-0 flex-1 truncate text-left underline"
                aria-current={item.id === conversation || undefined}
                onClick={() => open(item.id)}
              >
                {item.title}
              </button>
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                aria-label={`Delete ${item.title}`}
                onClick={() => forget(item.id)}
              >
                ×
              </Button>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}

function Answer({
  message,
  onSuggestion,
}: {
  message: Message;
  onSuggestion: (text: string) => void;
}) {
  const answer = message.answer;
  if (!answer) return null;
  return (
    <div className="flex flex-col gap-3 rounded border p-3 text-sm">
      {answer.sections.map((section, i) => (
        <section key={i} className="flex flex-col gap-2">
          <h2 className="font-medium">{section.title}</h2>
          <ul className="flex flex-col gap-1">
            {section.statements.map((statement, j) => (
              <li key={j} className="flex flex-wrap items-center gap-2">
                <Badge variant={statement.kind === "fact" ? "secondary" : "outline"}>
                  {label(statement.kind)}
                </Badge>
                <span>{statement.text}</span>
                {statement.links.map((link) => (
                  <Link
                    key={`${link.type}-${link.id}`}
                    href={PATHS[link.type](link.id)}
                    className="underline"
                  >
                    {link.label}
                  </Link>
                ))}
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">
            {section.agent} · {section.source} · checked {formatTime(section.as_of)}
          </p>
        </section>
      ))}
      {answer.limitations.map((line) => (
        <p key={line} className="text-xs text-muted-foreground">
          {line}
        </p>
      ))}
      {answer.suggestions.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {answer.suggestions.map((text) => (
            <li key={text}>
              <Button variant="outline" size="sm" onClick={() => onSuggestion(text)}>
                {text}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {message.trace.length > 0 && (
        <details>
          <summary className="cursor-pointer">How this was answered</summary>
          <ul className="mt-1 text-xs">
            {message.trace.map((step, i) => (
              <li key={i}>
                {step.agent}: {step.tool} {JSON.stringify(step.args)} — {label(step.status)},{" "}
                {step.duration_ms} ms
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
