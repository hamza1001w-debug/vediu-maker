import './dossier.css';
import './editor.css';
import '@xyflow/react/dist/style.css';
import './desktop.css';
export const metadata = {title:'Roshniflow | AI Video Automation',description:'Your connected Urdu video production workspace'};
export default function Layout({children}:{children:React.ReactNode}) {return <html lang="en" data-theme="dark" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{__html:"try{document.documentElement.dataset.theme=localStorage.getItem('studio-theme')==='light'?'light':'dark'}catch(e){}"}}/></head><body>{children}</body></html>;}
