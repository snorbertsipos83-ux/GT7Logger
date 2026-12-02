import Foundation

/// Egy irányított kísérlet: az app felolvassa a lépéseket, és mindegyiknél jelölést tesz a felvételbe.
struct Experiment: Identifiable {
    struct Step {
        let text: String
        /// Ennyi másodpercig tart; nil = a „Következő” gombra vár.
        let seconds: Int?
        /// Ha meg van adva, erre a csomagtípusra vált a lépés idejére.
        var heartbeat: Character? = nil
    }

    let id: String
    let title: String
    let goal: String
    let steps: [Step]
}

enum Experiments {
    static let all: [Experiment] = [
        Experiment(
            id: "csomagtipusok",
            title: "1. Csomagtípusok felderítése",
            goal: "Kideríti, hogy az A, B, C és ~ kérésre milyen méretű csomagok jönnek.",
            steps: [
                .init(text: "Menj ki a pályára, és vezess nyugodtan. Most A típusú csomagot kérek.", seconds: 10, heartbeat: "A"),
                .init(text: "Most B típusút.", seconds: 10, heartbeat: "B"),
                .init(text: "Most C típusút.", seconds: 10, heartbeat: "C"),
                .init(text: "Most hullámjelest.", seconds: 10, heartbeat: "~"),
            ]),
        Experiment(
            id: "allo",
            title: "2. Álló autó",
            goal: "Alapértékek: ami álló helyzetben is változik, az nem mozgáshoz kötött.",
            steps: [
                .init(text: "Állj meg, és ne nyúlj semmihez.", seconds: 15),
                .init(text: "Állva, üresben pörgesd fel a motort többször.", seconds: 10),
                .init(text: "Húzd be a kézifeket.", seconds: 5),
                .init(text: "Engedd ki a kézifeket.", seconds: 5),
            ]),
        Experiment(
            id: "gyorsitas-fekezes",
            title: "3. Gyorsítás és fékezés",
            goal: "Hosszirányú hatások: terhelésátadás, kerékcsúszás.",
            steps: [
                .init(text: "Egy hosszú egyenesben gyorsíts padlógázzal.", seconds: 10),
                .init(text: "Fékezz erősen, egyenesben.", seconds: 6),
                .init(text: "Gyorsíts újra padlógázzal.", seconds: 10),
                .init(text: "Gurulj gáz és fék nélkül.", seconds: 6),
                .init(text: "Fékezz erősen.", seconds: 6),
            ]),
        Experiment(
            id: "kanyar",
            title: "4. Bal és jobb kanyar",
            goal: "Oldalirányú hatások: melyik érték vált előjelet, mi változik oldalanként.",
            steps: [
                .init(text: "Tartósan kanyarodj balra, állandó sebességgel.", seconds: 15),
                .init(text: "Menj egyenesen.", seconds: 5),
                .init(text: "Tartósan kanyarodj jobbra, állandó sebességgel.", seconds: 15),
                .init(text: "Menj egyenesen.", seconds: 5),
            ]),
        Experiment(
            id: "kiporgetes",
            title: "5. Kipörgetés",
            goal: "Hajtott kerék csúszása.",
            steps: [
                .init(text: "Kapcsold ki a kipörgésgátlót, és amikor szólok, állj meg.", seconds: nil),
                .init(text: "Állóból pörgesd ki a kerekeket padlógázzal.", seconds: 8),
                .init(text: "Engedd el a gázt.", seconds: 5),
                .init(text: "Kanyarban adj hirtelen sok gázt, hogy a far kicsússzon.", seconds: 8),
            ]),
        Experiment(
            id: "blokkolas",
            title: "6. Blokkolás",
            goal: "Fékező kerék csúszása.",
            steps: [
                .init(text: "Kapcsold ki az ABS-t, ha lehet, és gyorsíts fel.", seconds: nil),
                .init(text: "Fékezz teljes erővel, hogy blokkoljanak a kerekek.", seconds: 6),
                .init(text: "Engedd fel a féket.", seconds: 5),
            ]),
        Experiment(
            id: "talaj",
            title: "7. Talajtípusok",
            goal: "Felület: aszfalt, padka, fű, kavics.",
            steps: [
                .init(text: "Menj az aszfalton.", seconds: 8),
                .init(text: "Menj fel a padkára, és maradj rajta.", seconds: 8),
                .init(text: "Menj ki a fűre.", seconds: 8),
                .init(text: "Menj be a kavicságyba.", seconds: 8),
                .init(text: "Vissza az aszfaltra.", seconds: 8),
            ]),
        Experiment(
            id: "beallitas",
            title: "8. Beállítás változtatása",
            goal: "Ami a beállításra változik, az beállítási adat (pl. hasmagasság, kamber).",
            steps: [
                .init(text: "Menj egy kört az alap beállítással.", seconds: nil),
                .init(text: "Állíts egyetlen dolgot (például hasmagasságot vagy kambert), és jelöld a jegyzetben, mit.", seconds: nil),
                .init(text: "Menj egy kört az új beállítással.", seconds: nil),
            ]),
        Experiment(
            id: "stint",
            title: "9. Hosszú stint",
            goal: "Lassan változó értékek: kopás, üzemanyag, hőmérséklet.",
            steps: [
                .init(text: "Menj legalább tíz kört egyenletes tempóban. Ha végeztél, nyomd meg a Következőt.", seconds: nil),
            ]),
    ]
}
