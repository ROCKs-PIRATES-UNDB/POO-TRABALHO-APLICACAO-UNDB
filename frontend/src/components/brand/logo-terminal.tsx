/**
 * Símbolo do Terminal Portuário.
 *
 * Três módulos, como blocos de contêineres no pátio, separados por dois corredores de mesma
 * largura. Os corredores (espaço negativo) formam o T; o conjunto dos módulos desenha o P, cujo
 * bojo é um quarto de círculo com centro exato no cruzamento dos corredores (o raio de giro de um
 * guindaste a partir do eixo de circulação). O canto vazio inferior direito é o berço livre.
 *
 * Desenhado na grade de pixels de 36 (o tamanho do login, `size-9`): todas as arestas retas caem
 * em pixel inteiro, então o símbolo fica nítido a 36 px (e a 72 px em telas 2x), sem bordas
 * borradas. Laje 34×7; coluna 15×23; setor de raio 15; corredores de 4; margem de 1.
 * O favicon (`src/app/icon.svg` e `favicon.ico`) tem a mesma forma redesenhada na grade de 16.
 * Há uma segunda grade, de 32 (barra superior, `size-8`, 1 px do desenho = 1 px da tela): o desenho
 * ocupa 24×24, centrado (margem de 4, só respiro): laje 24×4; coluna 10×16; setor de raio 10;
 * corredores de 4. Sem escala: o container segue 32×32 e todas as arestas caem em pixel inteiro.
 * Use `tamanho` igual ao tamanho exibido em px para manter a nitidez.
 *
 * A cor vem de `currentColor`: use `text-brand` (azul-petróleo) no fundo claro e `text-white`
 * no escuro. Sem título, é decorativo (o nome do sistema já aparece em texto ao lado).
 */
const SIMBOLO = {
  36: "M1 1H35V8H1ZM1 12H16V35H1ZM20 12H35A15 15 0 0 1 20 27Z",
  32: "M4 4H28V8H4ZM4 12H14V28H4ZM18 12H28A10 10 0 0 1 18 22Z",
} as const;

export function LogoTerminal({
  tamanho = 36,
  className,
  titulo,
}: {
  /** Tamanho exibido, em px: escolhe a grade em que as arestas caem em pixel inteiro. */
  tamanho?: 32 | 36;
  className?: string;
  titulo?: string;
}) {
  return (
    <svg
      viewBox={`0 0 ${tamanho} ${tamanho}`}
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      role={titulo ? "img" : undefined}
      aria-label={titulo}
      aria-hidden={titulo ? undefined : true}
      focusable="false"
    >
      <path fill="currentColor" d={SIMBOLO[tamanho]} />
    </svg>
  );
}
