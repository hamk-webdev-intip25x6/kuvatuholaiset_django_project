import io
import random
from datetime import datetime, timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from gallery.models import Folder, Photo, Tag
from gallery.services.image_processor import process_image_file


class Command(BaseCommand):
    help = "Seeds database with demo user 'demo', folders 'jpgs' and 'NEWCARPIX', and 23 sample photos matching reference screenshots."

    def handle(self, *args, **options):
        User = get_user_model()
        # 1. Create or get demo user
        user, created = User.objects.get_or_create(username='demo')
        user.set_password('demo1234')
        user.is_staff = True
        user.is_superuser = True
        user.save()

        # Also create admin user
        admin, _ = User.objects.get_or_create(username='admin')
        admin.set_password('admin1234')
        admin.is_staff = True
        admin.is_superuser = True
        admin.save()

        self.stdout.write(self.style.SUCCESS("Demo users created: demo / demo1234, admin / admin1234"))

        # 2. Folders
        folder_jpgs, _ = Folder.objects.get_or_create(owner=user, name='jpgs')
        folder_newcarpix, _ = Folder.objects.get_or_create(owner=user, name='NEWCARPIX')

        # 3. Tags
        tags_data = ['drift', 'car', 'track', 'engine', 'smoke', 'toyota', 'nissan', 'red', 'black', 'green']
        tag_objs = {}
        for tname in tags_data:
            tag_obj, _ = Tag.objects.get_or_create(owner=user, name=tname)
            tag_objs[tname] = tag_obj

        # 4. 23 Photos for NEWCARPIX
        filenames = [
            ("DSC08693.jpg", "Close-up engine bay with custom turbo piping", ["engine", "car"], (45, 52, 54), False),
            ("DSC08698.jpg", "Front profile race coupe in pit garage", ["car", "toyota"], (30, 40, 60), False),
            ("DSC08699.jpg", "Wide body track car under maintenance tent", ["car", "black"], (40, 40, 45), False),
            ("DSC08705.jpg", "Emerald green widebody sports coupe front view", ["car", "green"], (20, 80, 50), False),
            ("DSC08710.jpg", "Crimson drift missile with hood vents and decals", ["car", "red", "drift"], (180, 30, 30), True),
            ("DSC08711.jpg", "Aggressive red front fascia with open intercooler", ["car", "red", "engine"], (150, 25, 25), False),
            ("DSC08715.jpg", "Rear quarter wide livery drift car in garage", ["car", "red"], (130, 40, 50), False),
            ("DSC08718.jpg", "Red sports car staged under paddock canopy", ["car", "red"], (160, 35, 35), False),
            ("DSC08723.jpg", "Red sports sedan front clip close up inspection", ["car", "red"], (170, 30, 30), True),
            ("DSC08731.jpg", "Tandem drift cornering with dense tire smoke", ["drift", "smoke", "track"], (80, 85, 90), False),
            ("DSC08750.jpg", "Red coupe initiating high angle drift entry", ["drift", "car", "track"], (120, 50, 60), False),
            ("DSC08784.jpg", "Heavy smoke cloud during chase run under stadium lights", ["smoke", "track"], (50, 55, 60), False),
            ("DSC08809.jpg", "Black and gold race car clipping apex curb", ["car", "track"], (40, 45, 40), False),
            ("DSC08844.jpg", "Red vintage track sedan on pit lane tarmac", ["car", "red"], (140, 40, 40), False),
            ("DSC08845.jpg", "Teal and black race car secured on transport trailer", ["car"], (30, 100, 90), False),
            ("DSC08854.jpg", "Open bonnet engine bay inspection before heats", ["engine", "car"], (35, 35, 40), False),
            ("DSC08859.jpg", "Pair of competition cars sliding past spectator wall", ["drift", "track"], (70, 75, 80), False),
            ("DSC08875.jpg", "Grey and white drift cars staged at starting line", ["car", "track"], (75, 80, 85), False),
            ("DSC08890.jpg", "High speed drift transition past marshal tower", ["drift", "track", "smoke"], (60, 65, 75), False),
            ("DSC08894.jpg", "Distant cars battling through lingering tire smoke", ["smoke", "track"], (85, 90, 95), False),
            ("DSC08909.jpg", "Driver with trophy bib smiling post podium celebration", ["track"], (110, 90, 80), False),
            ("DSC09025.jpg", "Driver celebrating mid-air leap near rocky embankment", ["track"], (60, 70, 65), False),
            ("DSC09100.jpg", "Blue sedan drifting at full throttle in dense haze", ["drift", "car", "smoke"], (40, 60, 110), False),
        ]

        base_time = timezone.now() - timedelta(days=20)

        for idx, (fname, desc, ptags, color, is_fav) in enumerate(filenames):
            if Photo.objects.filter(owner=user, folder=folder_newcarpix, original_filename=fname).exists():
                continue

            # Generate synthetic realistic photographic graphic
            img = Image.new('RGB', (1600, 1000), color=color)
            draw = ImageDraw.Draw(img)

            # Draw stylized studio / track background grid & vignette
            for y in range(0, 1000, 40):
                line_color = (int(color[0] * 0.8), int(color[1] * 0.8), int(color[2] * 0.8))
                draw.line([(0, y), (1600, y)], fill=line_color, width=1)
            
            # Draw vehicle body outline / artistic geometry
            draw.rectangle([(200, 450), (1400, 820)], fill=(int(color[0] * 1.3), int(color[1] * 1.3), int(color[2] * 1.3)), outline=(255, 255, 255), width=2)
            draw.polygon([(400, 450), (600, 250), (1050, 250), (1250, 450)], fill=(int(color[0] * 0.6), int(color[1] * 0.6), int(color[2] * 0.6)), outline=(220, 220, 220), width=2)
            # Wheels
            draw.ellipse([(350, 700), (550, 900)], fill=(20, 20, 20), outline=(200, 200, 200), width=4)
            draw.ellipse([(1050, 700), (1250, 900)], fill=(20, 20, 20), outline=(200, 200, 200), width=4)

            # Caption label on graphic
            draw.text((60, 60), f"SANE GALLERY // {fname}", fill=(240, 240, 240))
            draw.text((60, 90), f"{desc}", fill=(180, 180, 180))

            buf = io.BytesIO()
            img.save(buf, format='JPEG', quality=90)
            buf.seek(0)

            # Process image to generate preview and thumbnail
            processed = process_image_file(buf, fname)
            buf.seek(0)

            photo_date = base_time + timedelta(hours=idx * 6)
            photo = Photo.objects.create(
                owner=user,
                folder=folder_newcarpix,
                original_file=ContentFile(buf.read(), name=fname),
                preview_image=processed['preview_content'],
                thumbnail=processed['thumb_content'],
                original_filename=fname,
                file_format='JPEG',
                file_size=processed['file_size'],
                width=1600,
                height=1000,
                description=desc,
                is_favourite=is_fav,
                date_created=photo_date,
                metadata_date=photo_date - timedelta(hours=1),
            )
            for tname in ptags:
                photo.tags.add(tag_objs[tname])

        self.stdout.write(self.style.SUCCESS(f"Successfully seeded {len(filenames)} photos into 'NEWCARPIX' folder!"))
