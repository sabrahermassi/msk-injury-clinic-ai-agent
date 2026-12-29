export default function CountsCard({ title, counts }: { title: string; counts: { label: string; count: number }[] }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      <dl className="record">
        {counts.map(({ label, count }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{count}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
