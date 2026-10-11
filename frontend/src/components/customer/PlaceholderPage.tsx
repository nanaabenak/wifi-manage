type Props = {
  title: string;
  description: string;
  /** Optional note about which API a later agent will wire */
  upcoming?: string;
};

/** Shared empty/placeholder surface for routes not yet built by feature agents. */
export default function PlaceholderPage({ title, description, upcoming }: Props) {
  return (
    <div className="customer-page animate-fade-in">
      <h1 className="customer-page-title">{title}</h1>
      <p className="customer-page-sub">{description}</p>
      <div className="customer-panel">
        <p style={{ margin: 0, color: 'var(--color-surface-600)', fontSize: 14 }}>
          This screen is a placeholder. Navigation and auth are live; the full
          feature lands in a later milestone.
        </p>
        {upcoming && (
          <p
            style={{
              margin: '12px 0 0',
              fontSize: 13,
              color: 'var(--color-surface-500)',
            }}
          >
            Planned: {upcoming}
          </p>
        )}
      </div>
    </div>
  );
}
