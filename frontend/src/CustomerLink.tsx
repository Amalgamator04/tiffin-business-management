import { Link } from 'react-router-dom';
import type { ReactNode } from 'react';

type CustomerLinkProps = {
  customerId: string;
  children: ReactNode;
  className?: string;
};

export default function CustomerLink({ customerId, children, className = 'customer-link' }: CustomerLinkProps) {
  return (
    <Link className={className} to={`/reports/customer/${encodeURIComponent(customerId)}`}>
      {children}
    </Link>
  );
}
