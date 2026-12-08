import { useQuery } from '@tanstack/react-query';

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

async function checkConnection(): Promise<'connected' | 'database-unavailable'> {
  const response = await fetch(`${API}/health/`);

  if (response.status === 503) {
    return 'database-unavailable';
  }

  if (!response.ok) {
    throw new Error('Backend is unavailable');
  }

  const result: { database?: string } = await response.json();
  return result.database === 'connected' ? 'connected' : 'database-unavailable';
}

export default function ConnectionNotice() {
  const { data, error } = useQuery({
    queryKey: ['connection-status'],
    queryFn: checkConnection,
    refetchInterval: 5000,
    retry: false,
  });

  if (!error && (!data || data === 'connected')) {
    return null;
  }

  const databaseUnavailable = data === 'database-unavailable';

  return (
    <div className="connection-notice" role="alert" aria-live="assertive">
      <strong>{databaseUnavailable ? 'Database unavailable' : 'Backend unavailable'}</strong>
      <span>
        {databaseUnavailable
          ? 'Check that PostgreSQL is running and the local database settings in .env are correct.'
          : 'In the backend folder, run: python manage.py runserver 127.0.0.1:8000.'}
      </span>
    </div>
  );
}
