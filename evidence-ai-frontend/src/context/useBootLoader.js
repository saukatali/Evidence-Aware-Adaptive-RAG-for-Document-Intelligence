import { useContext } from 'react';
import { LoadingContext } from './loadingContextInstance';

export function useBootLoader() {
  return useContext(LoadingContext);
}
