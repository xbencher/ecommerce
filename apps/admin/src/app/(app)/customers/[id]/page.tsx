import { csrfToken } from "@repo/auth";
import { Badge, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { ORDER_STATUS, rupees, when, type OrderStatus } from "@/lib/operations";

import { addNote, setBlocked, updateCustomer } from "../actions.ts";
import { SEGMENTS } from "../segments.ts";

export const metadata: Metadata = { title: "Customer" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

function isOrderStatus(value: string): value is OrderStatus {
  return value in ORDER_STATUS;
}

export default async function CustomerPage({ params }: Props): Promise<ReactNode> {
  const profile = await requirePermission("customers:read");
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const customer = await must(
    (await adminApi()).GET("/admin/customers/{customer_id}", {
      params: { path: { customer_id: id } },
    }),
  );
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/customers">← Customers</Link>}
        title={customer.full_name}
        description={`${customer.email} · customer since ${when(customer.created_at)}`}
      />
      <ul className="flex flex-wrap gap-2">
        {customer.segments.map((segment) => (
          <li key={segment}>
            <Badge tone={segment === "blocked" ? "sale" : "neutral"}>{SEGMENTS[segment]}</Badge>
          </li>
        ))}
        <li>
          <Badge>{customer.email_verified ? "Email verified" : "Email not verified"}</Badge>
        </li>
        <li>
          <Badge>{customer.totp_enabled ? "Two-step sign-in on" : "Password only"}</Badge>
        </li>
      </ul>
      <dl className="grid gap-4 sm:grid-cols-3">
        <div className="border border-border px-5 py-4">
          <dt className="label-caps text-fg-muted">Paid orders</dt>
          <dd className="text-3xl tabular-nums">{customer.orders}</dd>
        </div>
        <div className="border border-border px-5 py-4">
          <dt className="label-caps text-fg-muted">Net spend</dt>
          <dd className="text-3xl tabular-nums">{rupees(customer.net_spend_minor)}</dd>
        </div>
        <div className="border border-border px-5 py-4">
          <dt className="label-caps text-fg-muted">Last signed in</dt>
          <dd className="text-xl">
            {customer.last_login_at === null ? "Never" : when(customer.last_login_at)}
          </dd>
        </div>
      </dl>

      <div className="grid gap-10 lg:grid-cols-2">
        <Section id="orders" title="Recent orders">
          {customer.recent_orders.length === 0 ? (
            <EmptyState title="No orders yet" />
          ) : (
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {customer.recent_orders.map((order) => (
                <li key={order.id} className="flex flex-wrap justify-between gap-4 py-3">
                  <Link href={`/orders/${order.id}`}>Order {order.number}</Link>
                  <span className="text-fg-muted">
                    {isOrderStatus(order.status) ? ORDER_STATUS[order.status] : order.status} ·{" "}
                    {rupees(order.total_minor, order.currency)} · {when(order.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
        <Section id="designs" title="Saved designs">
          {customer.designs.length === 0 ? (
            <EmptyState title="No saved designs" />
          ) : (
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {customer.designs.map((design) => (
                <li key={design.id} className="flex justify-between gap-4 py-3">
                  <span>{design.name ?? "Untitled design"}</span>
                  <span className="text-fg-muted">{when(design.updated_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <Section id="addresses" title="Addresses">
        {customer.addresses.length === 0 ? (
          <EmptyState title="No saved addresses" />
        ) : (
          <ul className="grid gap-4 md:grid-cols-2">
            {customer.addresses.map((address) => (
              <li key={address.id} className="border border-border px-5 py-4">
                <address className="not-italic">
                  {address.full_name}
                  <br />
                  {address.line1}
                  {address.line2 === null ? null : (
                    <>
                      <br />
                      {address.line2}
                    </>
                  )}
                  <br />
                  {address.city}, {address.state} {address.postal_code}
                  <br />
                  {address.phone}
                </address>
                {address.is_default_shipping ? <Badge>Default</Badge> : null}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section
        id="notes"
        title="Notes"
        description="Private to the team. Notes cannot be edited or deleted once added."
      >
        {customer.notes.length === 0 ? null : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {customer.notes.map((note) => (
              <li key={note.id} className="flex flex-col gap-1 py-3">
                <p className="whitespace-pre-line">{note.body}</p>
                <p className="text-sm text-fg-muted">
                  {note.author_name ?? "Former staff member"} · {when(note.created_at)}
                </p>
              </li>
            ))}
          </ul>
        )}
        {can(profile, "customers:notes") ? (
          <ActionForm
            action={addNote.bind(null, customer.id)}
            csrf={csrf}
            submitLabel="Add note"
            variant="secondary"
            resetOnSuccess
          >
            <Textarea label="New note" name="body" rows={3} maxLength={2000} required />
          </ActionForm>
        ) : null}
      </Section>

      {can(profile, "customers:update") ? (
        <Section
          id="profile"
          title="Profile"
          description="The email address is the customer's sign-in and can only be changed by them."
        >
          <ActionForm
            action={updateCustomer.bind(null, customer.id)}
            csrf={csrf}
            submitLabel="Save profile"
            className="grid gap-4 md:grid-cols-2"
          >
            <Input
              label="Full name"
              name="full_name"
              maxLength={120}
              defaultValue={customer.full_name}
              required
            />
            <Input
              label="Phone"
              name="phone"
              type="tel"
              maxLength={20}
              defaultValue={customer.phone ?? ""}
            />
          </ActionForm>
        </Section>
      ) : null}

      {can(profile, "customers:block") ? (
        <Section
          id="block"
          title={customer.blocked ? "Unblock" : "Block"}
          description={
            customer.blocked
              ? "Lets the customer sign in and order again."
              : "Signs the customer out everywhere and stops them signing in or ordering."
          }
        >
          <ActionForm
            action={setBlocked.bind(null, customer.id)}
            csrf={csrf}
            submitLabel={customer.blocked ? "Unblock customer" : "Block customer"}
            variant={customer.blocked ? "primary" : "secondary"}
            {...(customer.blocked ? {} : { confirm: "Block this customer and sign them out?" })}
          >
            {customer.blocked ? null : <input type="hidden" name="blocked" value="on" />}
            <Input label="Reason" name="reason" maxLength={300} required />
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
