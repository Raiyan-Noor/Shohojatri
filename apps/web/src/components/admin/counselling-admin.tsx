"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { BookingStateChip } from "@/components/counselling/parts";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { TextField } from "@/components/ui/text-field";
import { api, unwrap } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import type { components } from "@/lib/api/schema";
import { todayInBangladesh } from "@/lib/dates";

type CounsellorRow = components["schemas"]["CounsellorAdminOut"];
type Statement = components["schemas"]["Statement"];

const PANEL_KEY = ["admin", "counselling", "counsellors"] as const;
const statementKey = (month: string) => ["admin", "counselling", "statement", month] as const;
const CHARGES_KEY = ["admin", "payments"] as const;

/** `/admin/counselling` (COUNSELLING_SPEC §9): who counsels and for what fee, the monthly
 *  statement settlement is worked out from, CaaS charges, and returning a forfeited ৳10. */
export function CounsellingAdmin() {
  const t = useTranslations("admin.counselling");
  return (
    <div className="flex w-full flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("title")}</h1>
        <p className="m-0 text-text-2">{t("subtitle")}</p>
      </header>
      <Panel />
      <MonthlyStatement />
      <Charges />
    </div>
  );
}

function Panel() {
  const t = useTranslations("admin.counselling");
  const query = useQuery({
    queryKey: PANEL_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/admin/counselling/counsellors")),
  });
  return (
    <section className="flex flex-col gap-3">
      <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("panel")}</h2>
      <QueryView query={query} empty={<p className="m-0 text-text-2">{t("noSpecialists")}</p>}>
        {(rows) => (
          <ul className="m-0 grid list-none gap-3 p-0 lg:grid-cols-2">
            {rows.map((row) => (
              <li key={row.user_id}>
                <PanelRow row={row} />
              </li>
            ))}
          </ul>
        )}
      </QueryView>
    </section>
  );
}

function PanelRow({ row }: { row: CounsellorRow }) {
  const t = useTranslations("admin.counselling");
  const errorMessage = useErrorMessage();
  const queryClient = useQueryClient();
  const [fee, setFee] = useState(row.fee_bdt === null ? "" : String(row.fee_bdt));
  const set = useMutation({
    mutationFn: (body: { on: boolean; fee_bdt?: number | null }) =>
      unwrap(
        api.PUT("/api/v1/admin/users/{user_id}/counsellor", {
          params: { path: { user_id: row.user_id } },
          body,
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: PANEL_KEY }),
  });
  const on = row.counsellor_since !== null;
  const feeValue = fee === "" ? null : Number(fee);

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col">
          <b className="text-navy">{row.name}</b>
          {row.specialty && <span className="text-small text-text-2">{row.specialty}</span>}
          <span className="text-small text-text-2">
            {row.registration_no
              ? t("registration", { no: row.registration_no })
              : t("noRegistration")}
          </span>
        </div>
        <Switch
          checked={on}
          label={t("onPanel", { name: row.name })}
          disabled={set.isPending}
          onChange={(next) => set.mutate(next ? { on: true, fee_bdt: feeValue } : { on: false })}
        />
      </div>
      <div className="flex items-end gap-2">
        <TextField
          label={t("fee")}
          inputMode="numeric"
          value={fee}
          onChange={(event) => setFee(event.target.value.replace(/\D/g, "").slice(0, 6))}
          className="flex-1"
        />
        {on && (
          <Button
            variant="secondary"
            size="sm"
            loading={set.isPending}
            disabled={feeValue === null || feeValue === row.fee_bdt}
            onClick={() => set.mutate({ on: true, fee_bdt: feeValue })}
          >
            {t("saveFee")}
          </Button>
        )}
      </div>
      {on && row.upcoming > 0 && (
        <span className="text-small text-text-2">{t("upcoming", { count: row.upcoming })}</span>
      )}
      {on && <span className="text-small text-text-3">{t("offWarning")}</span>}
      {set.isError && <p className="m-0 text-small text-danger">{errorMessage(set.error)}</p>}
    </Card>
  );
}

function MonthlyStatement() {
  const t = useTranslations("admin.counselling");
  const [month, setMonth] = useState(todayInBangladesh().slice(0, 7));
  const query = useQuery({
    queryKey: statementKey(month),
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/counselling/statement", { params: { query: { month } } })),
  });
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("statement")}</h2>
        <TextField
          label={t("month")}
          type="month"
          value={month}
          onChange={(event) => event.target.value && setMonth(event.target.value)}
        />
      </div>
      <QueryView query={query}>
        {(data) => <StatementBody statement={data} month={month} />}
      </QueryView>
    </section>
  );
}

function StatementBody({ statement, month }: { statement: Statement; month: string }) {
  const t = useTranslations("admin.counselling");
  const tFee = useTranslations("counselling.fee");
  const tCredit = useTranslations("counselling.credit");
  const format = useFormatter();
  const errorMessage = useErrorMessage();
  const queryClient = useQueryClient();
  const restore = useMutation({
    mutationFn: (creditId: number) =>
      unwrap(
        api.POST("/api/v1/admin/counselling/credits/{credit_id}/restore", {
          params: { path: { credit_id: creditId } },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: statementKey(month) }),
  });

  if (statement.rows.length === 0) return <p className="m-0 text-text-2">{t("noSessions")}</p>;
  return (
    <div className="flex flex-col gap-4">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-[15px]">
          <thead>
            <tr className="border-b border-border-1 text-small text-text-2">
              <th className="py-2 pr-3">{t("counsellor")}</th>
              <th className="py-2 pr-3">{t("sessions")}</th>
              <th className="py-2 pr-3">{t("completed")}</th>
              <th className="py-2 pr-3">{t("noShows")}</th>
              <th className="py-2 pr-3">{t("cancelled")}</th>
              <th className="py-2">{t("creditsApplied")}</th>
            </tr>
          </thead>
          <tbody>
            {statement.rows.map((row) => (
              <tr key={row.counsellor_id} className="border-b border-border-1">
                <td className="py-2 pr-3">
                  <b>{row.name}</b>
                  {row.registration_no && (
                    <span className="block text-small text-text-2">{row.registration_no}</span>
                  )}
                </td>
                <td className="py-2 pr-3">{format.number(row.sessions)}</td>
                <td className="py-2 pr-3">
                  {format.number(row.completed)}
                  {row.interrupted > 0 && (
                    <span className="block text-small text-text-3">
                      {t("interrupted", { count: row.interrupted })}
                    </span>
                  )}
                </td>
                <td className="py-2 pr-3">
                  {t("noShowSplit", { parent: row.no_show_parent, doctor: row.no_show_counsellor })}
                </td>
                <td className="py-2 pr-3">
                  {t("cancelSplit", {
                    parent: row.cancelled_by_parent,
                    doctor: row.cancelled_by_counsellor,
                  })}
                </td>
                <td className="py-2">
                  {format.number(row.credits_applied)} ·{" "}
                  {tFee("amount", { amount: row.credits_applied_bdt })}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 className="m-0 font-display text-[17px] font-bold text-text-1">{t("bookings")}</h3>
      <ul className="m-0 grid list-none gap-2 p-0">
        {statement.bookings.map((booking) => (
          <li key={booking.id}>
            <Card tone="flat" className="flex flex-col gap-1.5 p-4">
              <span className="flex flex-wrap items-center justify-between gap-2">
                <b>
                  {format.dateTime(new Date(booking.starts_at), {
                    day: "numeric",
                    month: "short",
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </b>
                <BookingStateChip state={booking.state} />
              </span>
              <span className="text-small text-text-2">
                {t("bookingLine", {
                  counsellor: booking.counsellor_name,
                  parent: booking.parent_name,
                  fee: booking.fee_bdt,
                })}
              </span>
              <span className="text-small text-text-2">
                {t(`payment.${booking.payment}`)}
                {booking.credit && ` · ${tCredit(booking.credit.state)}`}
              </span>
              {booking.problems.map((problem) => (
                <span key={problem.at} className="text-small text-amber-ink">
                  {t("problem", { by: t(`by.${problem.by}`), text: problem.text })}
                </span>
              ))}
              {booking.credit?.state === "forfeited" && (
                <Button
                  variant="secondary"
                  size="sm"
                  icon={RotateCcw}
                  loading={restore.isPending && restore.variables === booking.credit.id}
                  onClick={() => booking.credit && restore.mutate(booking.credit.id)}
                >
                  {t("restore")}
                </Button>
              )}
            </Card>
          </li>
        ))}
      </ul>
      {restore.isError && (
        <p className="m-0 text-small text-danger">{errorMessage(restore.error)}</p>
      )}
    </div>
  );
}

function Charges() {
  const t = useTranslations("admin.counselling");
  const format = useFormatter();
  const query = useQuery({
    queryKey: CHARGES_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/admin/payments")),
  });
  return (
    <section className="flex flex-col gap-3">
      <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("charges")}</h2>
      <p className="m-0 text-small text-text-2">{t("chargesHint")}</p>
      <QueryView query={query} empty={<p className="m-0 text-text-2">{t("noCharges")}</p>}>
        {(rows) => (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[15px]">
              <thead>
                <tr className="border-b border-border-1 text-small text-text-2">
                  <th className="py-2 pr-3">{t("chargeWhen")}</th>
                  <th className="py-2 pr-3">{t("chargeWho")}</th>
                  <th className="py-2 pr-3">{t("chargeAmount")}</th>
                  <th className="py-2">{t("chargeState")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="border-b border-border-1">
                    <td className="py-2 pr-3">
                      {format.dateTime(new Date(row.created_at), {
                        dateStyle: "medium",
                        timeStyle: "short",
                      })}
                    </td>
                    <td className="py-2 pr-3">{row.user_name}</td>
                    <td className="py-2 pr-3">৳{row.amount}</td>
                    <td className="py-2 font-mono text-small">
                      {row.state}
                      {row.status_code && ` (${row.status_code})`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </QueryView>
    </section>
  );
}
