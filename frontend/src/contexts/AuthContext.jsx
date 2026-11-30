import { createContext, useState, useEffect } from 'react';
import { api } from '../api';

export const AuthContext = createContext(null);

// Visitante local: o app funciona sem login mesmo se a sessão do servidor não puder ser criada.
const guest = () => {
  let role = 'construtora';
  try { role = localStorage.getItem('guestProfile') || role; } catch { /* sem armazenamento */ }
  return { name: 'Visitante', role, is_admin: false };
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem('token');
    if (token) {
      api.get('/auth/me')
        .then(res => {
          setUser(res);
          localStorage.setItem('user', JSON.stringify(res));
        })
        .catch(() => {
          localStorage.removeItem('token');
          localStorage.removeItem('user');
          setUser(guest());
        })
        .finally(() => setLoading(false));
    } else {
      // Demonstração pública: sem token, tenta abrir uma sessão de visitante (o servidor decide se permite).
      api.post('/auth/demo', {})
        .then(async res => {
          localStorage.setItem('token', res.access_token);
          const me = await api.get('/auth/me');
          setUser(me);
          localStorage.setItem('user', JSON.stringify(me));
        })
        .catch(() => setUser(guest()))
        .finally(() => setLoading(false));
    }
  }, []);

  const updateProfile = async (profile) => {
    try { localStorage.setItem('guestProfile', profile); } catch { /* sem armazenamento */ }
    if (!localStorage.getItem('token')) {
      setUser(current => ({ ...current, role: profile }));
      return;
    }
    const updatedUser = await api.patch('/auth/me/profile', { profile });
    setUser(updatedUser);
    localStorage.setItem('user', JSON.stringify(updatedUser));
  };

  return (
    <AuthContext.Provider value={{ user, loading, updateProfile }}>
      {children}
    </AuthContext.Provider>
  );
}
