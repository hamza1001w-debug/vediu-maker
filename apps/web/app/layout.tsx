import './local-studio.css';

export const metadata = { title: 'Roshniflow | Local video studio', description: 'Create and track videos on your computer.' };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
