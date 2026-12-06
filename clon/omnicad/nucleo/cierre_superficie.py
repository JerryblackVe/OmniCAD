"""Cierre de una superficie (sin bordes libres). Va en el núcleo: solo `nucleo/` conoce el kernel."""


def superficie_cerrada(forma):
    """Una superficie sin bordes libres; no implica que se pueda convertir en sólido."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Shell

    cascarones = TopExp_Explorer(forma, TopAbs_SHELL)
    tiene_caras = False
    while cascarones.More():
        cascaron = cascarones.Current()
        if not TopExp_Explorer(cascaron, TopAbs_FACE).More() or not BRep_Tool.IsClosed_s(cascaron):
            return False
        tiene_caras = True
        cascarones.Next()
    # Una esfera puede ser una cara suelta, no un cascarón.
    caras = TopExp_Explorer(forma, TopAbs_FACE, TopAbs_SHELL)
    constructor = BRep_Builder()
    while caras.More():
        cascaron = TopoDS_Shell()
        constructor.MakeShell(cascaron)
        constructor.Add(cascaron, caras.Current())
        if not BRep_Tool.IsClosed_s(cascaron):
            return False
        tiene_caras = True
        caras.Next()
    return tiene_caras
