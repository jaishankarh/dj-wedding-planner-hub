import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { type BlockRow, FEATURES, type HotelRow, nightText, problem, rupees, type RoomTypeRow } from "./hotelTypes";
import { NoPermission } from "./NoPermission";
import { PlacePicker } from "./PlacePicker";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Hotels (Spec 6.1, #305): Hotels made from Places, their Room Types and Room Blocks. Manage Setup holders change
// things; Manage Bookings holders read. Usual prices are shown and set only with View Costs.

const FEATURE_TEXT = Object.fromEntries(FEATURES);
const label = "flex flex-col gap-1 text-sm font-medium text-stone-700";

async function call(path: string, method: string, body?: unknown): Promise<{ ok: boolean; body: { error?: string; id?: string } }> {
  const response = await apiFetch(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  return { ok: response.ok, body: await response.json().catch(() => ({})) };
}

/** `/hotels`. */
export function Hotels() {
  const access = useMyAccess();
  const [hotels, setHotels] = useState<HotelRow[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let live = true;
    apiFetch("/hotels")
      .then(async (r) => (live && r.ok ? setHotels((await r.json()).hotels) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [version]);

  if (access && !access.permissions.includes("manage_setup") && !access.permissions.includes("manage_bookings")) {
    return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  }
  const maySetUp = !!access?.permissions.includes("manage_setup");
  const mayCost = !!access?.permissions.includes("view_costs");

  async function addFrom(place: { id: string }) {
    const made = await call("/hotels", "POST", { place_id: place.id });
    if (!made.ok) return setError(problem(made.body.error));
    setError("");
    setAdding(false);
    setOpen(made.body.id ?? null);
    reload();
  }

  const groups: [string, HotelRow[]][] = [];
  for (const h of hotels ?? []) {
    const group = groups.find(([city]) => city.toLowerCase() === h.city.toLowerCase());
    if (group) group[1].push(h);
    else groups.push([h.city, [h]]);
  }

  return (
    <Page eyebrow="Setup" title="Hotels" back={{ to: "/setup", label: "Setup" }}>
      {!maySetUp && <p className="text-sm text-stone-600">You can read Hotels here. Manage Setup is needed to change them.</p>}
      {maySetUp && (
        <section className={card} aria-label="Add a Hotel">
          {adding ? (
            <>
              <p className="text-sm text-stone-600">Pick the Place the Hotel is. The Hotel is made from it.</p>
              <PlacePicker kind="hotel" label="Search for the Hotel's Place" onPicked={addFrom} />
              <button type="button" onClick={() => setAdding(false)} className={secondary}>Cancel</button>
            </>
          ) : (
            <button type="button" onClick={() => setAdding(true)} className={secondary}>Add a Hotel</button>
          )}
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        </section>
      )}
      {hotels && hotels.length === 0 && <p className="text-sm text-stone-500">No Hotels yet.</p>}
      {groups.map(([city, rows]) => (
        <section key={city} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold text-stone-900">{city}</h2>
          <ul className="flex flex-col gap-3">
            {rows.map((h) => (
              <li key={h.id}>
                <HotelCard hotel={h} open={open === h.id} maySetUp={maySetUp} mayCost={mayCost}
                  onToggle={() => setOpen(open === h.id ? null : h.id)} onChanged={reload} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Page>
  );
}

function HotelCard({ hotel, open, maySetUp, mayCost, onToggle, onChanged }: {
  hotel: HotelRow; open: boolean; maySetUp: boolean; mayCost: boolean; onToggle: () => void; onChanged: () => void;
}) {
  return (
    <div data-testid="hotel" className={card}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <span className="text-base font-semibold text-stone-900">{hotel.name}</span>
          <span className="text-sm text-stone-600">{hotel.active_room_types} Room Type{hotel.active_room_types === 1 ? "" : "s"}</span>
        </div>
        {hotel.id_required_at_check_in && <span className="shrink-0 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">ID at check-in</span>}
      </div>
      <button type="button" aria-expanded={open} aria-label={`Open ${hotel.name}`} onClick={onToggle} className={secondary}>{open ? "Close" : "Open"}</button>
      {open && <HotelDetail id={hotel.id} maySetUp={maySetUp} mayCost={mayCost} onChanged={onChanged} />}
    </div>
  );
}

function HotelDetail({ id, maySetUp, mayCost, onChanged }: { id: string; maySetUp: boolean; mayCost: boolean; onChanged: () => void }) {
  const [hotel, setHotel] = useState<HotelRow | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    apiFetch(`/hotels/${id}`)
      .then(async (r) => (live && r.ok ? setHotel(await r.json()) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id, version]);
  if (!hotel) return <p className="text-sm text-stone-500">Loading…</p>;
  const refresh = () => { setVersion((v) => v + 1); onChanged(); };
  return (
    <div className="flex flex-col gap-4 border-t border-stone-200 pt-3">
      {maySetUp ? <HotelForm hotel={hotel} onSaved={refresh} /> : <HotelFacts hotel={hotel} />}
      <RoomTypes hotel={hotel} maySetUp={maySetUp} mayCost={mayCost} onChanged={() => setVersion((v) => v + 1)} />
    </div>
  );
}

function HotelFacts({ hotel }: { hotel: HotelRow }) {
  return (
    <ul className="text-sm text-stone-700">
      <li>{hotel.id_required_at_check_in ? "ID is required at check-in." : "ID is not required at check-in."}</li>
      {hotel.check_in_time && <li>Check-in from {hotel.check_in_time}</li>}
      {hotel.check_out_time && <li>Check-out by {hotel.check_out_time}</li>}
      {hotel.vendor_name && <li>Run by {hotel.vendor_name}</li>}
      {hotel.note && <li>{hotel.note}</li>}
    </ul>
  );
}

function HotelForm({ hotel, onSaved }: { hotel: HotelRow; onSaved: () => void }) {
  const [idRequired, setIdRequired] = useState(hotel.id_required_at_check_in);
  const [checkIn, setCheckIn] = useState(hotel.check_in_time ?? "");
  const [checkOut, setCheckOut] = useState(hotel.check_out_time ?? "");
  const [note, setNote] = useState(hotel.note ?? "");
  const [vendorId, setVendorId] = useState(hotel.vendor_id ?? "");
  const [vendors, setVendors] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    let live = true;
    apiFetch("/vendors?active=true")
      .then(async (r) => (live && r.ok ? setVendors((await r.json()).vendors) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaved("");
    const done = await call(`/hotels/${hotel.id}`, "PATCH", {
      vendor_id: vendorId || null, id_required_at_check_in: idRequired, check_in_time: checkIn || null, check_out_time: checkOut || null, note: note.trim() || null,
    });
    if (!done.ok) return setError(problem(done.body.error));
    setError("");
    setSaved("Saved.");
    onSaved();
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-3">
      <label className="flex items-center gap-3 text-base text-stone-800">
        <input type="checkbox" className="h-5 w-5" checked={idRequired} onChange={(e) => setIdRequired(e.target.checked)} />
        ID required at check-in
      </label>
      <label className={label}>Vendor (optional)
        <select className={input} value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
          <option value="">No Vendor</option>
          {hotel.vendor_id && !vendors.some((v) => v.id === hotel.vendor_id) && <option value={hotel.vendor_id}>{hotel.vendor_name}</option>}
          {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
        </select>
      </label>
      <label className={label}>Check-in time
        <input type="time" className={input} value={checkIn} onChange={(e) => setCheckIn(e.target.value)} />
      </label>
      <label className={label}>Check-out time
        <input type="time" className={input} value={checkOut} onChange={(e) => setCheckOut(e.target.value)} />
      </label>
      <label className={label}>Note
        <textarea className={input} rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button type="submit" className={primary}>Save Hotel</button>
      {saved && <p role="status" className="text-sm text-stone-700">{saved}</p>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </form>
  );
}

function RoomTypes({ hotel, maySetUp, mayCost, onChanged }: { hotel: HotelRow; maySetUp: boolean; mayCost: boolean; onChanged: () => void }) {
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [blocksFor, setBlocksFor] = useState<string | null>(null);
  const rooms = hotel.room_types ?? [];
  return (
    <section className="flex flex-col gap-3" aria-label="Room Types">
      <h3 className="text-base font-semibold text-stone-900">Room Types</h3>
      {rooms.length === 0 && <p className="text-sm text-stone-500">No Room Types yet.</p>}
      {rooms.map((r) => (
        <div key={r.id} data-testid="room-type" className="flex flex-col gap-2 rounded-lg border border-stone-200 p-3">
          <div className="flex items-start justify-between gap-2">
            <span className="text-base font-medium text-stone-900">{r.name}</span>
            {!r.active && <span className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">Inactive</span>}
          </div>
          <span className="text-sm text-stone-600">Sleeps {r.sleeps}, up to {r.max_occupancy} with extra beds</span>
          {r.features.length > 0 && <span className="text-sm text-stone-600">{r.features.map((f) => FEATURE_TEXT[f]).join(" · ")}</span>}
          {typeof r.usual_price_per_night === "number" && <span className="text-sm text-stone-700">{rupees(r.usual_price_per_night)} a night{typeof r.extra_bed_price === "number" ? `, extra bed ${rupees(r.extra_bed_price)}` : ""}</span>}
          <div className="flex gap-2">
            {maySetUp && <button type="button" aria-label={`Edit ${r.name}`} onClick={() => setEditing(editing === r.id ? null : r.id)} className={`${secondary} flex-1`}>{editing === r.id ? "Close" : "Edit"}</button>}
            <button type="button" aria-label={`Room Block for ${r.name}`} onClick={() => setBlocksFor(blocksFor === r.id ? null : r.id)} className={`${secondary} flex-1`}>{blocksFor === r.id ? "Hide block" : "Room Block"}</button>
          </div>
          {editing === r.id && <RoomTypeForm hotelId={hotel.id} room={r} mayCost={mayCost} onSaved={() => { setEditing(null); onChanged(); }} />}
          {blocksFor === r.id && <Blocks roomTypeId={r.id} maySetUp={maySetUp} />}
        </div>
      ))}
      {maySetUp && (editing === "new"
        ? <RoomTypeForm hotelId={hotel.id} mayCost={mayCost} onSaved={() => { setEditing(null); onChanged(); }} onCancel={() => setEditing(null)} />
        : <button type="button" onClick={() => setEditing("new")} className={secondary}>Add a Room Type</button>)}
    </section>
  );
}

function RoomTypeForm({ hotelId, room, mayCost, onSaved, onCancel }: { hotelId: string; room?: RoomTypeRow; mayCost: boolean; onSaved: () => void; onCancel?: () => void }) {
  const [name, setName] = useState(room?.name ?? "");
  const [sleeps, setSleeps] = useState(String(room?.sleeps ?? 2));
  const [maximum, setMaximum] = useState(String(room?.max_occupancy ?? room?.sleeps ?? 2));
  const [features, setFeatures] = useState<string[]>(room?.features ?? []);
  const [usual, setUsual] = useState(room?.usual_price_per_night != null ? String(room.usual_price_per_night) : "");
  const [extra, setExtra] = useState(room?.extra_bed_price != null ? String(room.extra_bed_price) : "");
  const [active, setActive] = useState(room?.active ?? true);
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = { name, sleeps: Number(sleeps), max_occupancy: Number(maximum), features };
    if (room) body.active = active;
    if (mayCost) {
      body.usual_price_per_night = usual.trim() === "" ? null : Number(usual);
      body.extra_bed_price = extra.trim() === "" ? null : Number(extra);
    }
    const done = room ? await call(`/room-types/${room.id}`, "PATCH", body) : await call(`/hotels/${hotelId}/room-types`, "POST", body);
    if (!done.ok) return setError(problem(done.body.error));
    onSaved();
  }

  return (
    <form onSubmit={save} aria-label={room ? `Edit ${room.name}` : "New Room Type"} className="flex flex-col gap-3 border-t border-stone-200 pt-3">
      <label className={label}>Room Type name
        <input className={input} value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className={label}>Sleeps
          <input type="number" inputMode="numeric" min={1} className={input} value={sleeps} onChange={(e) => setSleeps(e.target.value)} />
        </label>
        <label className={label}>Max occupancy
          <input type="number" inputMode="numeric" min={1} className={input} value={maximum} onChange={(e) => setMaximum(e.target.value)} />
        </label>
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-medium text-stone-700">Features</legend>
        {FEATURES.map(([key, text]) => (
          <label key={key} className="flex items-center gap-3 text-base text-stone-800">
            <input type="checkbox" className="h-5 w-5" checked={features.includes(key)}
              onChange={(e) => setFeatures(e.target.checked ? [...features, key] : features.filter((f) => f !== key))} />
            {text}
          </label>
        ))}
      </fieldset>
      {mayCost && (
        <div className="grid grid-cols-2 gap-3">
          <label className={label}>Usual price per night (₹)
            <input type="number" inputMode="numeric" min={0} className={input} value={usual} onChange={(e) => setUsual(e.target.value)} />
          </label>
          <label className={label}>Extra-bed price (₹)
            <input type="number" inputMode="numeric" min={0} className={input} value={extra} onChange={(e) => setExtra(e.target.value)} />
          </label>
        </div>
      )}
      {room && (
        <label className="flex items-center gap-3 text-base text-stone-800">
          <input type="checkbox" className="h-5 w-5" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Active
        </label>
      )}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={primary}>{room ? "Save Room Type" : "Add Room Type"}</button>
      {onCancel && <button type="button" onClick={onCancel} className={secondary}>Cancel</button>}
    </form>
  );
}

function Blocks({ roomTypeId, maySetUp }: { roomTypeId: string; maySetUp: boolean }) {
  const [blocks, setBlocks] = useState<BlockRow[] | null>(null);
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch(`/room-types/${roomTypeId}/blocks`)
      .then(async (r) => (live && r.ok ? setBlocks((await r.json()).blocks) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [roomTypeId, version]);
  const reload = () => { setEditing(null); setVersion((v) => v + 1); };
  return (
    <div className="flex flex-col gap-3 border-t border-stone-200 pt-3" aria-label="Room Block nights">
      {blocks && blocks.length === 0 && <p className="text-sm text-stone-500">No nights held yet.</p>}
      <ul className="flex flex-col gap-2">
        {(blocks ?? []).map((b) => (
          <li key={b.night} data-testid="block-night" className="flex flex-col gap-2 rounded-lg bg-stone-50 p-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm text-stone-800">{nightText(b.night)}: {b.rooms_held} room{b.rooms_held === 1 ? "" : "s"}, release {nightText(b.release_date)}</span>
              {maySetUp && <button type="button" aria-label={`Edit ${nightText(b.night)}`} onClick={() => setEditing(editing === b.night ? null : b.night)} className="shrink-0 text-sm font-medium text-rose-700">{editing === b.night ? "Close" : "Edit"}</button>}
            </div>
            {editing === b.night && <NightForm roomTypeId={roomTypeId} block={b} onSaved={reload} />}
          </li>
        ))}
      </ul>
      {maySetUp && <RunForm roomTypeId={roomTypeId} onSaved={reload} />}
    </div>
  );
}

function NightForm({ roomTypeId, block, onSaved }: { roomTypeId: string; block: BlockRow; onSaved: () => void }) {
  const [held, setHeld] = useState(String(block.rooms_held));
  const [release, setRelease] = useState(block.release_date);
  const [error, setError] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const done = await call(`/room-types/${roomTypeId}/blocks/${block.night}`, "PATCH", { rooms_held: Number(held), release_date: release });
    if (!done.ok) return setError(problem(done.body.error));
    onSaved();
  }
  return (
    <form onSubmit={save} className="flex flex-col gap-2">
      <label className={label}>Rooms held this night
        <input type="number" inputMode="numeric" min={0} className={input} value={held} onChange={(e) => setHeld(e.target.value)} />
      </label>
      <label className={label}>Release date for this night
        <input type="date" className={input} value={release} onChange={(e) => setRelease(e.target.value)} />
      </label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={primary}>Save this night</button>
    </form>
  );
}

function RunForm({ roomTypeId, onSaved }: { roomTypeId: string; onSaved: () => void }) {
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [held, setHeld] = useState("");
  const [release, setRelease] = useState("");
  const [error, setError] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const done = await call(`/room-types/${roomTypeId}/blocks`, "POST", { first_night: first, last_night: last || first, rooms_held: Number(held), release_date: release });
    if (!done.ok) return setError(problem(done.body.error));
    setError("");
    onSaved();
  }
  return (
    <form onSubmit={save} aria-label="Hold rooms for a run of nights" className="flex flex-col gap-2">
      <p className="text-sm font-medium text-stone-700">Hold rooms for a run of nights</p>
      <label className={label}>First night
        <input type="date" className={input} value={first} onChange={(e) => setFirst(e.target.value)} />
      </label>
      <label className={label}>Last night
        <input type="date" className={input} value={last} onChange={(e) => setLast(e.target.value)} />
      </label>
      <label className={label}>Rooms held each night
        <input type="number" inputMode="numeric" min={0} className={input} value={held} onChange={(e) => setHeld(e.target.value)} />
      </label>
      <label className={label}>Release date
        <input type="date" className={input} value={release} onChange={(e) => setRelease(e.target.value)} />
      </label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={secondary}>Hold these nights</button>
    </form>
  );
}
