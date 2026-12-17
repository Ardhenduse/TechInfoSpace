export interface UserPublic {
  id: string;
  email: string;
  username: string;
  full_name: string;
  system_role: string;
  avatar_url: string | null;
  is_active: boolean;
}

export interface TokenPairResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthSessionResponse {
  tokens: TokenPairResponse;
  user: UserPublic;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  email: string;
  username: string;
  full_name: string;
  password: string;
}
