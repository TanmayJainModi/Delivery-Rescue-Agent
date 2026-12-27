import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { ChatList, type Filters } from "./ChatList";
import { ChatView } from "./ChatView";
import { NumbersBar } from "./NumbersBar";
import { Overview } from "./Overview";
import { Mark } from "../Page";
import type { Details, List, Numbers, Period, WrongReply } from "./types";
import "./ops.css";

type Me = { name: string; practice: boolean };
const chatInUrl = () => location.pathname.split("/")[2] || "";

export function Ops() {
  const [me, setMe] = useState<Me | null>();
  const check = useCallback(() => { api<Me>("/ops/me").then(setMe, () => setMe(null)); }, []);
  useEffect(check, [check]);
  if (me === undefined) return null;
  return me ? <Desk me={me} loggedOut={() => setMe(null)} /> : <Login done={check} />;
}

function Login({ done }: { done: () => void }) {
  const [name, setName] = useState(localStorage.getItem("ops_name") ?? "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function logIn(event: React.FormEvent) {
    event.preventDefault();
    try {
      await api("/ops/login", { name, password });
      localStorage.setItem("ops_name", name);
      done();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <main className="ops login">
      <form onSubmit={logIn}>
        <h1>Dellivery rescue desk</h1>
        <label>Your name
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} autoComplete="name" />
          <small>Shown in the history when you take over a chat or fix a delivery.</small>
        </label>
        <label>Team password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
                 autoComplete="current-password" />
        </label>
        {error && <p className="problem" role="alert">{error}</p>}
        <button>Log in</button>
      </form>
    </main>
  );
}

function Desk({ me, loggedOut }: { me: Me; loggedOut: () => void }) {
  const [filters, setFilters] = useState<Filters>({
    status: "", brand: "", reason: "", language: "", search: "", practice: me.practice });
  const [open, setOpen] = useState(chatInUrl);
  const [list, setList] = useState<List>();
  const [numbers, setNumbers] = useState<Numbers>();
  const [period, setPeriod] = useState<Period>("all");
  const [wrong, setWrong] = useState<WrongReply[]>([]);
  const [chat, setChat] = useState<Details>();
  const [offline, setOffline] = useState("");
  const latest = useRef(0);  // an older answer must not overwrite a newer one

  const refresh = useCallback(async () => {
    const mine = ++latest.current;
    const query = new URLSearchParams({ ...filters, practice: String(filters.practice) });
    try {
      const [newList, newNumbers, newChat, newWrong] = await Promise.all([
        api<List>(`/ops/chats?${query}`),
        api<Numbers>(`/ops/numbers?practice=${filters.practice}&period=${period}`),
        open ? api<Details>(`/ops/chats/${open}`) : undefined,
        open ? undefined : api<WrongReply[]>(`/ops/wrong-replies?practice=${filters.practice}`),
      ]);
      if (mine !== latest.current) return;
      setList(newList);
      setNumbers(newNumbers);
      setChat(newChat);
      if (newWrong) setWrong(newWrong);
      setOffline("");
    } catch (e) {
      if (mine !== latest.current) return;
      if (e instanceof ApiError && e.status === 401) loggedOut();
      else if (e instanceof ApiError && e.status === 404) show("");
      else setOffline("Can't reach the server. What you see may be old.");
    }
  }, [filters, open, period, loggedOut]);

  useEffect(() => {
    const first = setTimeout(refresh, 150);  // lets someone finish typing a search
    const timer = setInterval(refresh, 4000);
    return () => { clearTimeout(first); clearInterval(timer); };
  }, [refresh]);

  useEffect(() => {
    const back = () => setOpen(chatInUrl());
    addEventListener("popstate", back);
    return () => removeEventListener("popstate", back);
  }, []);

  const waiting = list?.counts.needs_person ?? 0;
  useEffect(() => { document.title = `${waiting ? `(${waiting}) ` : ""}Rescue desk`; }, [waiting]);

  function show(id: string) {
    history.pushState(null, "", id ? `/ops/${id}` : "/ops");
    setOpen(id);
  }
  async function act(path: string, body: unknown = {}) {
    try {
      const changed = await api<Details>(`/ops/chats/${open}/${path}`, body);
      latest.current++;
      setChat(changed);
    } finally {
      refresh();
    }
  }
  async function logOut() {
    await api("/ops/logout", {}).catch(() => {});
    loggedOut();
  }

  const current = chat?.id === open ? chat : undefined;
  return (
    <div className={open ? "ops desk reading" : "ops desk"}>
      <header className="top">
        <h1><a href="/ops" onClick={(e) => { if (!e.ctrlKey && !e.metaKey) { e.preventDefault(); show(""); } }}><Mark />Rescue desk</a></h1>
        {numbers && <NumbersBar numbers={numbers} period={period} open={() => {
          show("");
          // On a phone the results are below the list
          setTimeout(() => document.querySelector(".overview")?.scrollIntoView({ block: "nearest" }));
        }} />}
        <p className="me"><a href="/">Main site</a> {me.name} <button className="quiet" onClick={logOut}>Log out</button></p>
      </header>
      {offline && <p className="problem offline" role="alert">{offline}</p>}
      <ChatList list={list} filters={filters} change={setFilters} open={open} show={show} />
      {current ? <ChatView key={current.id} chat={current} me={me.name} act={act} close={() => show("")} />
        : !open && list && numbers
          ? <Overview numbers={numbers} period={period} setPeriod={setPeriod} wrong={wrong} list={list} show={show} pick={(status) => setFilters({ ...filters, status })}
                      filtered={!!(filters.status || filters.brand || filters.reason || filters.language || filters.search)} />
          : <main className="overview" />}
    </div>
  );
}
