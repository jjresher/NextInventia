"use client";

import { useState, useEffect, useRef } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { Sparkles, Send, ChevronDown, Bot, User, X } from "lucide-react";
import ReactMarkdown from "react-markdown";
import Link from "next/link";
import { getSafeHttpsUrl, getSafePatentPath } from "@/lib/urlSafety.mjs";
import {
  buildChatHistory,
  readChatContext,
  removeLegacyChatContext,
} from "@/lib/chatContext.mjs";
import {
  ApiCancelledError,
  fetchPatentById,
  sendChat,
  type ChatMessage,
  type Patent,
} from "@/lib/api";

type Message = ChatMessage;

function ChatLink({ href, children }: { href?: string; children?: React.ReactNode }) {
  const patentPath = getSafePatentPath(href);
  if (patentPath) {
    return (
      <Link
        href={patentPath}
        className="inline-flex items-center gap-1 px-2 py-0.5 bg-primary-100 text-primary-700 rounded-md font-mono text-xs font-medium hover:bg-primary-200 transition-colors"
      >
        {children}
      </Link>
    );
  }

  const externalUrl = getSafeHttpsUrl(href);
  if (!externalUrl) {
    return <span className="break-all text-gray-600">{children} (enlace no permitido)</span>;
  }

  return (
    <a
      href={externalUrl.href}
      target="_blank"
      rel="noopener noreferrer"
      title={`Abrir sitio externo: ${externalUrl.hostname}`}
      className="break-all underline text-primary-600 hover:text-primary-800"
    >
      {children} <span className="text-[0.85em]">({externalUrl.hostname})</span>
    </a>
  );
}

function welcomeMessage(
  patentCount: number,
  contextLabel: string,
  patent?: Patent
): Message {
  if (patentCount === 1 && patent) {
    return {
      role: "model",
      content: `Hola! Estoy listo para ayudarte con la patente **${patent.pn ?? ""}** — ${patent.ti ?? ""}. ¿Qué quieres saber?`,
    };
  }
  if (patentCount > 0) {
    return {
      role: "model",
      content: `Hola! Encontré **${patentCount} patentes** para "${contextLabel}". ¿Qué quieres saber sobre estos resultados?`,
    };
  }
  return {
    role: "model",
    content: "Hola! Soy PatentBot. Busca algo o abre una patente y podré ayudarte a analizarla.",
  };
}

export default function FloatingChat() {
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const [open, setOpen] = useState(false);
  const [patentIds, setPatentIds] = useState<number[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [loadingContext, setLoadingContext] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const activeChatRequest = useRef<AbortController | null>(null);

  // Recarga contexto cuando cambia la ruta (incluso con chat abierto)
  useEffect(() => {
    const contextRequest = new AbortController();
    const patentMatch = pathname.match(/^\/patentes\/(\d+)$/);
    const query = searchParams.get("q");

    // El reinicio del contexto vive en la limpieza del efecto: React la ejecuta
    // antes de volver a correrlo cuando cambian la ruta, la búsqueda o `open`.
    const resetContext = () => {
      contextRequest.abort();
      setPatentIds([]);
      setMessages([]);
      setLoadingContext(false);
    };

    if (!open) return resetContext;

    removeLegacyChatContext(sessionStorage);

    // La carga se difiere a una microtarea para no actualizar estado de forma
    // síncrona dentro del efecto (regla react-hooks/set-state-in-effect).
    Promise.resolve().then(() => {
      if (contextRequest.signal.aborted) return;

      if (patentMatch) {
        setLoadingContext(true);
        fetchPatentById(Number(patentMatch[1]), {
          signal: contextRequest.signal,
        })
          .then((patent) => {
            setPatentIds([patent.id]);
            setMessages([welcomeMessage(1, patent.pn ?? "", patent)]);
          })
          .catch((error) => {
            if (!(error instanceof ApiCancelledError)) {
              setMessages([welcomeMessage(0, "")]);
            }
          })
          .finally(() => {
            if (!contextRequest.signal.aborted) setLoadingContext(false);
          });
      } else if (pathname === "/" && query) {
        const cached = readChatContext(sessionStorage, query);
        if (cached) {
          setPatentIds(cached.patentIds);
          setMessages([welcomeMessage(cached.patentIds.length, query)]);
        } else {
          setMessages([welcomeMessage(0, query)]);
        }
      } else {
        setMessages([welcomeMessage(0, "")]);
      }
    });

    return resetContext;
  }, [pathname, searchParams, open]);

  useEffect(() => {
    return () => activeChatRequest.current?.abort();
  }, [pathname, open]);

  useEffect(() => {
    if (open) bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  async function sendMessage() {
    const text = input.trim();
    if (!text || loading) return;

    const userMsg: Message = { role: "user", content: text };
    const newHistory = [...messages, userMsg];
    setMessages(newHistory);
    setInput("");
    setLoading(true);
    activeChatRequest.current?.abort();
    const request = new AbortController();
    activeChatRequest.current = request;

    try {
      const reply = await sendChat(
        text,
        buildChatHistory(messages.slice(1)),
        patentIds,
        { signal: request.signal }
      );
      setMessages([...newHistory, { role: "model", content: reply }]);
    } catch (err) {
      if (err instanceof ApiCancelledError) return;
      const msg = err instanceof Error ? err.message : "Error desconocido";
      console.error("[FloatingChat]", msg);
      setMessages([
        ...newHistory,
        { role: "model", content: `⚠️ ${msg}` },
      ]);
    } finally {
      if (activeChatRequest.current === request) {
        activeChatRequest.current = null;
        setLoading(false);
      }
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  }

  return (
    <div className="fixed bottom-4 right-4 z-40 flex flex-col items-end gap-2">
      {/* Panel — abre hacia arriba */}
      {open && (
        <div className="w-80 flex flex-col bg-white/95 backdrop-blur-sm border border-gray-200 rounded-2xl shadow-2xl shadow-primary-500/10 overflow-hidden"
          style={{ height: "480px" }}
        >
          {/* Header del panel */}
          <div className="flex items-center justify-between px-4 py-3 bg-gradient-to-r from-primary-600 to-accent-600 text-white">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4" />
              <span className="font-semibold text-sm">PatentBot</span>
              {patentIds.length > 0 && (
                <span className="px-2 py-0.5 bg-white/20 rounded-full text-xs">
                  {patentIds.length} {patentIds.length === 1 ? "patente" : "patentes"}
                </span>
              )}
            </div>
            <button onClick={() => setOpen(false)} className="p-1 hover:bg-white/20 rounded-lg transition-colors">
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Mensajes */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {loadingContext ? (
              <div className="flex items-center justify-center h-full text-sm text-gray-400">
                Cargando contexto...
              </div>
            ) : (
              messages.map((msg, i) => (
                <div key={i} className={`flex gap-2 ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                  {msg.role === "model" && (
                    <div className="shrink-0 w-7 h-7 rounded-full bg-gradient-to-br from-primary-500 to-accent-500 flex items-center justify-center">
                      <Bot className="w-3.5 h-3.5 text-white" />
                    </div>
                  )}
                  <div className={`max-w-[85%] px-3 py-2 rounded-2xl text-sm leading-relaxed ${
                    msg.role === "user"
                      ? "bg-gradient-to-r from-primary-600 to-accent-600 text-white rounded-br-sm"
                      : "bg-gray-100 text-gray-800 rounded-bl-sm"
                  }`}>
                    {msg.role === "model" ? (
                      <ReactMarkdown
                        components={{
                          p: ({ children }) => <p className="mb-1 last:mb-0">{children}</p>,
                          strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
                          ul: ({ children }) => <ul className="list-disc pl-4 space-y-0.5 mb-3">{children}</ul>,
                          ol: ({ children }) => <ol className="list-decimal pl-4 space-y-0.5">{children}</ol>,
                          li: ({ children }) => <li>{children}</li>,
                          code: ({ children }) => <code className="bg-gray-200 px-1 rounded text-xs font-mono">{children}</code>,
                          a: ChatLink,
                        }}
                      >
                        {msg.content}
                      </ReactMarkdown>
                    ) : (
                      msg.content
                    )}
                  </div>
                  {msg.role === "user" && (
                    <div className="shrink-0 w-7 h-7 rounded-full bg-gray-200 flex items-center justify-center">
                      <User className="w-3.5 h-3.5 text-gray-600" />
                    </div>
                  )}
                </div>
              ))
            )}

            {loading && (
              <div className="flex gap-2 justify-start">
                <div className="shrink-0 w-7 h-7 rounded-full bg-gradient-to-br from-primary-500 to-accent-500 flex items-center justify-center">
                  <Bot className="w-3.5 h-3.5 text-white" />
                </div>
                <div className="bg-gray-100 rounded-2xl rounded-bl-sm px-4 py-3">
                  <div className="flex gap-1">
                    <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                    <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                    <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                  </div>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Input */}
          <div className="p-3 border-t border-gray-100 flex gap-2 items-end">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Pregunta sobre estas patentes..."
              maxLength={2000}
              rows={1}
              className="flex-1 resize-none rounded-xl border border-gray-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-300 focus:border-transparent bg-gray-50 placeholder-gray-400"
              style={{ maxHeight: "80px" }}
            />
            <button
              onClick={sendMessage}
              disabled={!input.trim() || loading}
              className="shrink-0 w-9 h-9 rounded-xl bg-gradient-to-r from-primary-600 to-accent-600 text-white flex items-center justify-center hover:shadow-md transition-all disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* Botón flotante */}
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 px-4 py-2.5 bg-gradient-to-r from-primary-600 to-accent-600 text-white rounded-full shadow-lg shadow-primary-500/30 hover:shadow-xl hover:shadow-primary-500/40 hover:scale-105 transition-all duration-200 font-medium text-sm"
      >
        <Sparkles className="w-4 h-4" />
        PatentBot
        {open && <ChevronDown className="w-3.5 h-3.5 rotate-180" />}
      </button>
    </div>
  );
}
