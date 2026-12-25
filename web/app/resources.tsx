import Image from "next/image";
import { useState } from "react";
import { ChevronRight, Search } from "lucide-react";
import { money, productFor, type Workspace } from "./data";

export function Resources({ data, page }: { data: Workspace; page: string }) {
  const [query, setQuery] = useState("");
  const match = (value: string) =>
    value.toLowerCase().includes(query.toLowerCase().trim());
  if (page === "Insights") return <Insights data={data} />;
  const inventory = page === "Inventory";
  const sku = query.trim().toUpperCase();
  const exactPart =
    inventory &&
    Object.hasOwn(data.inventory, sku) &&
    !data.products.some((p) => p.sku === sku);
  const parts = data.products
    .flatMap((product) => {
      const listed = product.parts.map((part) => ({ part, product }));
      if (!inventory) return listed;
      for (const alt of data.substitutes) {
        if (product.parts.some((p) => p.sku === alt.original)) {
          listed.push({
            product,
            part: {
              ...alt,
              step: alt.fit,
              name: alt.name + " · fits " + alt.original,
            },
          });
        }
      }
      listed.push({
        product,
        part: {
          name: "Whole unit",
          sku: product.sku,
          cost: product.replacement_cost,
          step: "",
        },
      });
      return listed;
    })
    .filter(({ part, product }) =>
      exactPart
        ? part.sku === sku
        : match(
            [product.name, product.sku, part.name, part.sku, part.step].join(
              " ",
            ),
          ),
    );
  const policies = data.policies.filter((p) => match(p.title + p.text + p.ref));
  return (
    <main className="resource">
      <div className="line">
        <h1>{page}</h1>
        <label className="search">
          <Search />
          <input
            aria-label={"Search " + page}
            placeholder={
              inventory ? "Search parts..." : "Search policies and guides..."
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>
      {inventory ? (
        <section className="panel table">
          <div className="stock-row heading">
            <span>Product</span>
            <span>Component</span>
            <span>Cost</span>
            <span>Available</span>
          </div>
          {parts.map(({ part, product }) => (
            <div className="stock-row" key={part.sku}>
              <div className="stock-product">
                <Image
                  className="thumb"
                  width={46}
                  height={46}
                  src={"/products/" + product.image + ".webp"}
                  alt=""
                />
                <div>
                  {product.name}
                  <small>{product.sku}</small>
                </div>
              </div>
              <div>
                {part.name}
                <small>{part.sku}</small>
              </div>
              <div>{money(part.cost)}</div>
              <strong className={data.inventory[part.sku] ? "success" : "warn"}>
                {data.inventory[part.sku] || "Out"}
              </strong>
            </div>
          ))}
          {!parts.length && <p>No matching parts.</p>}
        </section>
      ) : (
        <>
          <section className="panel">
            <h2>Warranty policy</h2>
            {policies.map((p) => (
              <article key={p.ref}>
                <strong>
                  {p.ref} · {p.title}
                </strong>
                <p>{p.text}</p>
              </article>
            ))}
            {!policies.length && <p>No matching policies.</p>}
          </section>
          <section className="panel">
            <h2>Assembly guides</h2>
            {parts.map(({ product, part }) => (
              <details key={part.sku}>
                <summary>
                  {product.name} · {part.name}
                  <ChevronRight className="arrow" />
                </summary>
                <p>
                  {part.sku} · {part.step}
                </p>
              </details>
            ))}
            {!parts.length && <p>No matching guides.</p>}
          </section>
        </>
      )}
    </main>
  );
}

function Insights({ data }: { data: Workspace }) {
  const [include, setInclude] = useState(true);
  const cases = data.cases.filter((c) => include || !c.sample);
  const products = new Map(data.products.map((p) => [p.sku, p]));
  for (const item of cases) {
    if (!products.has(item.product))
      products.set(item.product, productFor(data, item));
  }
  const approved = cases.filter((c) => c.status === "Approved");
  const savings = approved.reduce((sum, item) => {
    if (item.fulfillment) return sum + item.fulfillment.savings;
    const product = productFor(data, item);
    return (
      sum +
      product.replacement_cost -
      product.parts.find((p) => p.sku === item.finding.part)!.cost
    );
  }, 0);
  return (
    <main className="resource">
      <div className="line">
        <h1>Insights</h1>
        <label className="toggle">
          <input
            type="checkbox"
            checked={include}
            onChange={(e) => setInclude(e.target.checked)}
          />{" "}
          Include sample cases
        </label>
      </div>
      <div className="metrics">
        <section className="panel">
          Total cases<h1>{cases.length}</h1>
        </section>
        <section className="panel">
          Approved replacements<h1>{approved.length}</h1>
        </section>
        <section className="panel">
          Estimated savings<h1 className="success">{money(savings)}</h1>
        </section>
      </div>
      <section className="panel">
        <h2>Case volume by product</h2>
        {Array.from(products.values()).map((p) => {
          const count = cases.filter((c) => c.product === p.sku).length;
          return (
            <div className="volume" key={p.sku}>
              <span>{p.name}</span>
              <progress value={count} max={cases.length || 1} />
              <strong>{count}</strong>
            </div>
          );
        })}
      </section>
      <p>
        Estimated savings compare the catalogue costs of a full replacement and
        the item actually reserved, including delivery. Whole product exchanges
        count as zero savings. Estimates exclude labor and actual returns.
      </p>
    </main>
  );
}
