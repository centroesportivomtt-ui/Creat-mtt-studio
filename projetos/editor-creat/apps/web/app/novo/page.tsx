import { redirect } from 'next/navigation';

// /novo é o atalho que o dono digita: o formulário mora em /projetos/novo (a senha é conferida lá).
export default function Novo() {
  redirect('/projetos/novo');
}
