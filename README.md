<div dir="rtl">

# 📲 Phoneconnect (PhoneCast)

העברת תמונות וסרטונים מהטלפון לכל מחשב, הקרנה שלהם על מסך המחשב ושיקוף מסך, בלי להתקין שום אפליקציה בטלפון.

🌐 **אתר האפליקציה:** https://ronzvulun117-collab.github.io/Phoneconnect/

**[⬇️ להורדה לחצו כאן](https://github.com/ronzvulun117-collab/Phoneconnect/releases/latest)**

## מה זה עושה

- **🖼️ העברה:** שולחים מהטלפון תמונות וסרטונים, כמה שרוצים בבת אחת, דרך ה-Wi-Fi ובלי כבל.
- **📺 הקרנה:** כל קובץ שנשלח יכול לעלות מיד במסך מלא במחשב.
- **🎮 שלט רחוק:** מהטלפון עוברים לקובץ הקודם או הבא, מפעילים או עוצרים סרטון, ומדלגים 10 שניות.
- **🪞 שיקוף מסך:** באנדרואיד דרך [scrcpy](https://github.com/Genymobile/scrcpy), ובאייפון דרך AirPlay.
- **🔒 מאובטח:** רק מי שסורק את קוד ה-QR יכול להתחבר, והקוד מתחלף בכל הפעלה.

## ⬇️ הורדה (אפליקציה מוכנה, בלי התקנות)

| מחשב | הורדה | פתיחה |
|---|---|---|
| 🪟 Windows | [PhoneCast-Windows.exe](https://github.com/ronzvulun117-collab/Phoneconnect/releases/latest/download/PhoneCast-Windows.exe) | לחיצה כפולה. אם מופיע "Windows protected your PC": More info ← Run anyway |
| 🍏 Mac (M1+) | [PhoneCast-Mac.zip](https://github.com/ronzvulun117-collab/Phoneconnect/releases/latest/download/PhoneCast-Mac.zip) | פותחים, ובפתיחה הראשונה: הגדרות ← פרטיות ואבטחה ← Open Anyway |
| 🐧 Linux | [PhoneCast-Linux](https://github.com/ronzvulun117-collab/Phoneconnect/releases/latest/download/PhoneCast-Linux) | `chmod +x PhoneCast-Linux && ./PhoneCast-Linux` |

האפליקציה נפתחת בחלון משלה, וסוגרים אותה בכפתור ⏻.

<details><summary>הרצה מקוד המקור (Python)</summary>

מורידים את [ה-ZIP](https://github.com/ronzvulun117-collab/Phoneconnect/archive/refs/heads/main.zip), מתקינים Python 3.8+ ומריצים `python3 phonecast.py`, או לוחצים על `הפעלה-Windows.bat` / `הפעלה-Mac.command`.
</details>

## בטלפון

1. מתחברים לאותה רשת Wi-Fi כמו המחשב.
2. סורקים עם המצלמה את קוד ה-QR שמופיע במחשב.
3. לוחצים **שליחת תמונות וסרטונים**, וזהו.

## שיקוף מסך

**אנדרואיד**
1. מתקינים במחשב את [scrcpy](https://github.com/Genymobile/scrcpy/releases). ב-Mac: `brew install scrcpy`, וב-Linux: `sudo apt install scrcpy`. אפשר גם לשים את התיקייה `scrcpy` ליד `phonecast.py`.
2. בטלפון נכנסים להגדרות ← אודות הטלפון, לוחצים 7 פעמים על **מספר Build**, ואז מפעילים באפשרויות המפתח את **ניפוי באגים ב-USB**.
3. מחברים את הטלפון בכבל ולוחצים **התחל שיקוף**.

**אייפון**
- **Mac:** פותחים את מרכז הבקרה ← **שיקוף מסך** ← בוחרים את המק. זה מובנה מ-macOS 12 ומעלה.
- **Windows / Linux:** מתקינים את [UxPlay](https://github.com/FDH2/UxPlay), ואז פותחים את מרכז הבקרה ← **שיקוף מסך**.

> שיקוף מסך של טלפון אי אפשר לעשות רק דרך הדפדפן, כי אנדרואיד ו-iOS לא מאפשרים את זה. לכן השיקוף עובר דרך הכלים האלה.

## הגדרות מתקדמות

| משתנה סביבה | ברירת מחדל | מה זה |
|---|---|---|
| `PHONECAST_PORT` | `8765` | הפורט של השרת |
| `PHONECAST_DIR` | `~/PhoneCast` | תיקיית השמירה |

הפעלה בלי לפתוח דפדפן: `python3 phonecast.py --no-browser`

## דרישות

Python 3.8 ומעלה בלבד. התוכנה בנויה מקובץ אחד ולא צריך להתקין ספריות נוספות.

</div>
