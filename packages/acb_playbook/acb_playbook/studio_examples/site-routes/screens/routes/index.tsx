import { useCallback, useEffect, useState } from "react";

import {
  Alert, Button, Card, CardContent, CardHeader, CardTitle, DataTable, Input, Label, PageHeader, useToast,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";
import { MapView, RouteSummary, formatDistance, formatDuration, useRoute } from "@cc/ui/maps";

import { endsOf, nextPick, type Place, type Trip } from "./trip";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const toast = useToast();
  const [trips, setTrips] = useState<Trip[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const [picked, setPicked] = useState<Place[]>([]);
  const [title, setTitle] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setTrips((await door.read({ action: "object:trip.list" })) as unknown as Trip[]);
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  // A saved trip draws its saved line, so it asks for no new route. Only the two clicks of a new trip ask for one.
  const open = trips.find((t) => t.id === openId) ?? null;
  const ends = open ? endsOf(open) : picked;
  const route = useRoute(open ? [] : picked);
  const line = open ? open.line : route.result?.line;

  const save = async () => {
    if (saving || !route.result) return;
    setSaving(true);
    try {
      // One write holds the two ends and the route. The member approves it on one card.
      const res = await door.run("object:trip.create", {
        data: {
          title: title.trim(),
          from_place: picked[0],
          to_place: picked[1],
          distance_m: route.result.distance_m,
          drive_time: route.result.duration_s,
          line: route.result.line,
        },
      });
      toast.show({ variant: res.ok ? "success" : "error", title: res.ok ? "Trip saved." : res.message ?? "Not saved." });
      if (res.ok) {
        setPicked([]);
        setTitle("");
        await load();
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4 p-4">
      <PageHeader
        title="Site routes"
        description="Click two places on the map to see the road between them."
        actions={open || picked.length ? (
          <Button variant="secondary" onClick={() => { setOpenId(null); setPicked([]); }}>New route</Button>
        ) : undefined}
      />
      <MapView
        label="The two ends of the route"
        height={420}
        emptyText="Click two places on the map."
        fit={open ? "markers" : "none"}
        markers={ends.map((p, i) => ({ id: i === 0 ? "from" : "to", lat: p.lat, lng: p.lng, label: i === 0 ? "From" : "To" }))}
        routes={line ? [{ id: "route", line }] : []}
        onMapClick={(place) => { setOpenId(null); setPicked((now) => nextPick(now, place)); }}
      />
      {open ? null : route.error ? (
        <Alert>{route.error}</Alert>
      ) : route.busy ? (
        <p className="text-sm text-muted-foreground">Finding the road</p>
      ) : (
        <RouteSummary result={route.result} />
      )}
      {route.result && !open ? (
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor="sr-title">Name of the trip</Label>
            <Input id="sr-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <Button variant="primary" disabled={saving || !title.trim()} onClick={() => void save()}>
            {saving ? "Saving" : "Save trip"}
          </Button>
        </div>
      ) : null}
      <Card>
        <CardHeader>
          <CardTitle>Saved trips</CardTitle>
        </CardHeader>
        <CardContent>
          <DataTable
            pageSize={10}
            filterable
            searchPlaceholder="Search trips"
            onRowClick={(row) => { setPicked([]); setOpenId(String(row.id)); }}
            columns={[
              { key: "title", header: "Trip" },
              { key: "distance_m", header: "Road distance", cell: ({ value }) => (value ? formatDistance(value) : "Not saved") },
              { key: "drive_time", header: "Drive time", cell: ({ value }) => (value ? formatDuration(value) : "Not saved") },
            ]}
            data={trips as unknown as Record<string, unknown>[]}
          />
        </CardContent>
      </Card>
    </div>
  );
}
