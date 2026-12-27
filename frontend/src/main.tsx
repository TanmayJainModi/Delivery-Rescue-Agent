import { createRoot } from "react-dom/client";
import "@fontsource-variable/anek-latin/standard.css";
import "@fontsource-variable/anek-devanagari/wght.css";
import "@fontsource-variable/anek-tamil/wght.css";
import "./base.css";
import { Break } from "./Break";
import { Chat } from "./Chat";
import { Home } from "./Home";
import { Ops } from "./ops/Ops";
import { Practice } from "./Practice";

const [, page, id] = location.pathname.split("/");
const TITLES: Record<string, string> = { practice: "Play the customer", break: "Try to break it", chat: "Dellivery chat" };
if (TITLES[page]) document.title = TITLES[page];
createRoot(document.getElementById("root")!).render(
  page === "ops" ? <Ops /> : page === "chat" && id ? <Chat id={id} />
    : page === "practice" ? <Practice /> : page === "break" ? <Break /> : <Home />);
