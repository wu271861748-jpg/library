import gzip, hashlib, pathlib, tempfile, unittest
import build_release as builder

XML=b'<?xml version="1.0"?><MA xmlns="http://schemas.malighting.de/grandma2/xml/MA" major_vers="3" minor_vers="9" stream_vers="60"><Info/><FixtureType name="Synthetic Test Fixture" mode="Mode 1"><manufacturer>Test Manufacturer</manufacturer></FixtureType></MA>'
REVISION='a'*40

class BuildTests(unittest.TestCase):
    def test_only_verified_source_paths_are_reclassified(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            source=root/'fixtures'
            named={
                'ARTFOX/Artfox-IPstrobe M @11ch.xml': '11ch',
                'Color Imagination/123@5155@118ch.xml': '123',
                'Other/123@5155@118ch.xml': '123',
                '7C Lighting/example.xml': '7C Lighting',
                'ARTFOX/Artfox-IPstrobe M @13ch.xml': 'Different verified brand',
            }
            for relative,manufacturer in named.items():
                file=source/relative
                file.parent.mkdir(parents=True,exist_ok=True)
                file.write_bytes(XML.replace(b'Test Manufacturer',manufacturer.encode()))
            result=builder.build(source,root/'out','updates-1',revision=REVISION)
            records={f['path'].split('/ma2/online-updates/',1)[1]: f
                     for group in result['index']['manufacturers'] for f in group['fixtures']}
            self.assertEqual([f['brand'] for f in records.values()].count('artfox'),1)
            self.assertEqual(records['Color Imagination/123@5155@118ch.xml']['manufacturer'],'Color Imagination')
            self.assertEqual(records['Other/123@5155@118ch.xml']['manufacturer'],'123')
            self.assertEqual(records['7C Lighting/example.xml']['manufacturer'],'7C Lighting')
            self.assertEqual(records['ARTFOX/Artfox-IPstrobe M @13ch.xml']['manufacturer'],'Different verified brand')
            for relative,record in records.items():
                original=XML.replace(b'Test Manufacturer',named[relative].encode())
                self.assertEqual((source/relative).read_bytes(),original)
                self.assertEqual(record['sha256'],hashlib.sha256(original).hexdigest())
            corrected=records['ARTFOX/Artfox-IPstrobe M @11ch.xml']
            old={**corrected,'path':'manufacturers/11ch/ma2/online-updates/ARTFOX/Artfox-IPstrobe M @11ch.xml'}
            prior={**result['index'],'manufacturers':[{'fixtures':[old]}]}
            migrated=builder.build(source,root/'migrated','updates-2',prior,revision='b'*40)
            artfox=next(b for b in migrated['index']['manufacturers'] if b['id']=='artfox')
            self.assertEqual(artfox['fixtures'][0]['downloadUrl'],old['downloadUrl'])

    def test_missing_manufacturer_is_omitted_without_deleting_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            source=root/'fixtures'
            source.mkdir()
            file=source/'unnamed.xml'
            raw=XML.replace(b'<manufacturer>Test Manufacturer</manufacturer>',b'<manufacturer/>')
            file.write_bytes(raw)
            (source/'valid.xml').write_bytes(XML)
            result=builder.build(source,root/'out','updates-1',revision=REVISION)
            self.assertEqual((result['files'],result['unlisted']),(1,1))
            self.assertEqual(file.read_bytes(),raw)
            self.assertEqual([b['id'] for b in result['index']['manufacturers']],['test-manufacturer'])

    def test_empty_does_not_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            (root/'fixtures').mkdir()
            result=builder.build(root/'fixtures',root/'out','updates-1',revision=REVISION)
            self.assertFalse(result['publish'])
            self.assertEqual(result['index']['version'],'updates-0')

    def test_metadata_only_immutable_files_and_unchanged_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            source=root/'fixtures'
            (source/'Test Manufacturer').mkdir(parents=True)
            original=gzip.compress(XML,mtime=0)
            file=source/'Test Manufacturer/test @1.xmlp'
            file.write_bytes(original)
            first=builder.build(source,root/'first','updates-1',revision=REVISION)
            self.assertEqual(first['index']['schema'],3)
            self.assertEqual(first['changedFiles'],1)
            record=first['index']['manufacturers'][0]['fixtures'][0]
            self.assertEqual(record['sha256'],hashlib.sha256(original).hexdigest())
            self.assertEqual(record['bytes'],len(original))
            self.assertEqual(record['downloadUrl'],f'https://raw.githubusercontent.com/{builder.REPOSITORY}/{REVISION}/fixtures/Test%20Manufacturer/test%20%401.xmlp')
            self.assertEqual(sorted(p.name for p in (root/'first').iterdir()),['catalog.json','upload-files.txt'])
            second=builder.build(source,root/'second','updates-2',first['index'],revision='b'*40)
            self.assertFalse(second['publish'])
            self.assertEqual(second['index'],first['index'])
            file.write_bytes(gzip.compress(XML.replace(b'Mode 1',b'Mode 2'),mtime=0))
            third=builder.build(source,root/'third','updates-3',first['index'],revision='c'*40)
            self.assertTrue(third['publish'])
            self.assertEqual(third['files'],1)
            self.assertEqual(third['changedFiles'],1)
            self.assertEqual(file.read_bytes()[:2],b'\x1f\x8b')
            self.assertIn('/'+'c'*40+'/',third['index']['manufacturers'][0]['fixtures'][0]['downloadUrl'])

    def test_previous_package_index_becomes_a_searchable_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            (root/'fixtures').mkdir()
            (root/'fixtures/test.xml').write_bytes(XML)
            old=dict(schema=2,kind='fixture-updates',repository=builder.REPOSITORY,version='updates-2',manufacturers=[])
            result=builder.build(root/'fixtures',root/'out','updates-3',old,revision=REVISION)
            self.assertTrue(result['publish'])
            self.assertEqual(result['index']['schema'],3)
            self.assertNotIn('package',result['index']['manufacturers'][0])

    def test_non_fixture_and_unpinned_urls_are_not_published(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            (root/'fixtures').mkdir()
            (root/'fixtures/plugin.xml').write_text('<MA><Plugin/></MA>')
            with self.assertRaises(ValueError):
                builder.build(root/'fixtures',root/'out','updates-1',revision=REVISION)
            (root/'fixtures/plugin.xml').write_bytes(XML)
            with self.assertRaises(ValueError):
                builder.build(root/'fixtures',root/'out','updates-1',revision='main')

if __name__=='__main__':
    unittest.main()
