/**
 * Íconos de la interfaz (librería Lucide).
 *
 * Toda la app importa los íconos desde aquí, con nombres del dominio. Así el
 * trazo y el tamaño son uniformes y cambiar de librería solo toca este archivo.
 */
import {
  ArrowDown,
  ArrowLeft,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Crosshair,
  Image as ImagenLucide,
  FolderArchive,
  Timer,
  UserRoundCog,
  ChartColumn,
  Check,
  CircleCheck,
  CircleAlert,
  CircleX,
  CloudUpload,
  CornerDownRight,
  Copy,
  Plug,
  SquareFunction,
  Database,
  Eraser,
  FileCode2,
  Globe,
  Gauge,
  BookOpen,
  Briefcase,
  Inbox,
  Info,
  KeyRound,
  ListChecks,
  Lock,
  MemoryStick,
  Moon,
  OctagonAlert,
  Play,
  Plus,
  RotateCcw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sun,
  TriangleAlert,
  WandSparkles,
  Workflow,
  X,
  ArrowRight,
  CircleMinus,
  CircleQuestionMark,
  CodeXml,
  Files,
  FileX2,
  GitBranch,
  GitCommitHorizontal,
  GitPullRequest,
  Layers,
  Link2,
  LoaderCircle,
  Paperclip,
  Table2,
  Search,
  Wrench,
} from 'lucide-react';

const TRAZO = 1.75;

function crearIcono(Componente) {
  function Icono({ className }) {
    return <Componente className={className} strokeWidth={TRAZO} aria-hidden="true" focusable="false" />;
  }
  Icono.displayName = `Icono(${Componente.displayName ?? 'Lucide'})`;
  return Icono;
}

// Navegación y acciones
export const IconoLuna = crearIcono(Moon);
export const IconoSol = crearIcono(Sun);
export const IconoEjecutar = crearIcono(Play);
export const IconoLimpiar = crearIcono(Eraser);
export const IconoRestaurar = crearIcono(RotateCcw);
export const IconoSubir = crearIcono(CloudUpload);
export const IconoArchivo = crearIcono(FileCode2);
export const IconoCerrar = crearIcono(X);
export const IconoBaseDatos = crearIcono(Database);
export const IconoNegocio = crearIcono(Briefcase);
export const IconoMotor = crearIcono(Server);
export const IconoReporte = crearIcono(ChartColumn);
export const IconoCopiar = crearIcono(Copy);
export const IconoCopiado = crearIcono(Check);
export const IconoAgregar = crearIcono(Plus);
export const IconoAnterior = crearIcono(ChevronLeft);
export const IconoSiguiente = crearIcono(ChevronRight);
export const IconoVolver = crearIcono(ArrowLeft);
export const IconoComprimido = crearIcono(FolderArchive);
export const IconoReloj = crearIcono(Timer);
export const IconoAumentar = crearIcono(ChevronUp);
export const IconoDisminuir = crearIcono(ChevronDown);
export const IconoMira = crearIcono(Crosshair);
export const IconoImagen = crearIcono(ImagenLucide);

// Estados
export const IconoEscudoCheck = crearIcono(ShieldCheck);
export const IconoEscudoAlerta = crearIcono(ShieldAlert);
// Casos poco comunes: persona con engranaje (el DBA valida; elegido por la usuaria, 21 nov.).
export const IconoDba = crearIcono(UserRoundCog);
export const IconoSolucion = crearIcono(CornerDownRight);
export const IconoBandeja = crearIcono(Inbox);
export const IconoErrorCirculo = crearIcono(CircleX);

// Severidades
export const IconoSeveridadCritica = crearIcono(OctagonAlert);
export const IconoSeveridadAlta = crearIcono(TriangleAlert);
export const IconoSeveridadMedia = crearIcono(CircleAlert);
export const IconoSeveridadBaja = crearIcono(Info);
export const IconoLlave = crearIcono(KeyRound);

// Métricas del plan de ejecución
export const IconoRejilla = crearIcono(Workflow);
export const IconoMemoria = crearIcono(MemoryStick);
export const IconoBarras = crearIcono(Gauge);
export const IconoHallazgo = crearIcono(ListChecks);

// Encabezado
export const IconoPunto = crearIcono(CircleCheck);
export const IconoLibro = crearIcono(BookOpen);
export const IconoCandado = crearIcono(Lock);
export const IconoGlobo = crearIcono(Globe);
export const IconoBajar = crearIcono(ArrowDown);
export const IconoGenerar = crearIcono(WandSparkles);

// Bitbucket
export const IconoEnlace = crearIcono(Link2);
export const IconoFlecha = crearIcono(ArrowRight);
export const IconoCapas = crearIcono(Layers);
export const IconoArchivos = crearIcono(Files);
export const IconoTabla = crearIcono(Table2);
export const IconoCodigo = crearIcono(CodeXml);
export const IconoPregunta = crearIcono(CircleQuestionMark);
export const IconoMenos = crearIcono(CircleMinus);
export const IconoEliminado = crearIcono(FileX2);
export const IconoAdjunto = crearIcono(Paperclip);
export const IconoCargando = crearIcono(LoaderCircle);
export const IconoPullRequest = crearIcono(GitPullRequest);
export const IconoRama = crearIcono(GitBranch);
export const IconoCommit = crearIcono(GitCommitHorizontal);
export const IconoEnchufe = crearIcono(Plug);
export const IconoFuncion = crearIcono(SquareFunction);

// Pasos del encabezado
export const IconoBuscar = crearIcono(Search);
export const IconoCorregir = crearIcono(Wrench);
