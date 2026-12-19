// Copyright 2026 Oaktreeapps
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//      https://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// Tests for VitalLoop's A2UI v1.0 catalog: what it declares, and that every
// component's example and every server screen passes its strict checks.

import 'dart:convert';

import 'package:a2ui_core/a2ui_core.dart';
import 'package:a2ui_flutter/a2ui_flutter.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:json_schema_builder/json_schema_builder.dart' show Schema;
import 'package:material_ui/material_ui.dart';
import 'package:vitalloop/catalog/shared/catalog_item.dart';
import 'package:vitalloop/catalog/vitalloop_catalog.dart';
import 'package:vitalloop/core/theme/surface_theme.dart';
import 'package:vitalloop/models/health_option.dart';
import 'package:vitalloop/screens/catalog_screen.dart';
import 'package:vitalloop/services/genui_session.dart';
import 'package:vitalloop/services/transport.dart';

import '../support/fake_backend.dart';

/// A processor that throws on anything a strict A2UI v1.0 renderer rejects.
MessageProcessor<ComponentImplementation> _strictProcessor() {
  final processor = MessageProcessor<ComponentImplementation>(
    catalogs: vitalLoopCatalogs(customItems: customCatalogItems, strict: true),
    validationConfig: ValidationConfig.strict,
  );
  addTearDown(processor.dispose);
  return processor;
}

void main() {
  test('the app has two v1.0 catalogs: the basic one and its own', () {
    final CatalogImplementation basic = basicUiCatalog();
    final CatalogImplementation own = vitalLoopCatalog();
    expect(basic.id, basicCatalogId);
    expect(basicCatalogId, BasicCatalog.v1_0Id);
    expect(own.id, vitalLoopCatalogId);
    expect(own.id, isNot(basic.id));
    expect(a2uiVersion, '1.0');
    for (final catalog in [basic, own]) {
      expect(catalog.protocolVersion, A2uiProtocolVersion.v1_0);
      final Map<String, Object?> document = catalog.toJson();
      expect(document['catalogId'], catalog.id);
      expect(document['protocolVersion'], '1.0');
    }
    expect(vitalLoopCatalogs().map((c) => c.id), [
      basicCatalogId,
      vitalLoopCatalogId,
    ]);
  });

  test('the basic catalog has the basic components; the app\'s catalog has '
      'only its own', () {
    final CatalogImplementation basic = basicUiCatalog();
    expect(
      basic.components.keys.toSet(),
      BasicCatalog.v1_0().components.keys.toSet(),
    );
    expect(basic.components, hasLength(18));
    expect(
      basic.functions.keys.toSet(),
      BasicCatalog.v1_0().functions.keys.toSet(),
    );
    expect(basic.functions, isNot(contains('count')));

    final CatalogImplementation own = vitalLoopCatalog(
      customItems: customCatalogItems,
    );
    expect(own.components.keys, [
      for (final CatalogItem item in customCatalogItems) item.name,
    ]);
    // No component is in both catalogs.
    expect(
      own.components.keys.toSet().intersection(basic.components.keys.toSet()),
      isEmpty,
    );
    // Its function, and the basic ones an expression with count may use.
    expect(own.functions, contains('count'));
    expect(own.functions.keys, containsAll(BasicCatalog.v1_0().functions.keys));
  });

  test('every flow mixes the same two catalogs', () {
    for (final HealthTrackingOption option in HealthTrackingOption.values) {
      final List<CatalogImplementation> catalogs = option.flow.catalogs;
      expect(catalogs.map((c) => c.id), [
        basicCatalogId,
        vitalLoopCatalogId,
      ], reason: option.name);
      for (final CatalogItem item in option.flow.customItems) {
        expect(catalogs.last.components, contains(item.name));
      }
    }
  });

  for (final CatalogItem item in [
    ...defaultCatalogItems,
    ...customCatalogItems,
  ]) {
    test('${item.name}: its example is a valid v1.0 screen', () {
      final MessageProcessor<ComponentImplementation> processor =
          _strictProcessor();
      processor.processMessages([
        {
          'version': '1.0',
          'createSurface': {'surfaceId': 's', 'catalogId': basicCatalogId},
        },
        {
          'version': '1.0',
          'updateComponents': {
            'surfaceId': 's',
            // As the catalog screen draws it: the app's own components
            // name their catalog.
            'components': inVitalLoopCatalog([
              for (final Object? component
                  in jsonDecode(item.exampleData.first()) as List)
                (component! as Map).cast<String, Object?>(),
            ], customCatalogItems),
          },
        },
      ]);
      final SurfaceModel<ComponentImplementation> surface = processor.model
          .getSurface('s')!;
      expect(surface.componentsModel.get('root'), isNotNull);
      // The example is written the v1.0 way.
      expect(item.exampleData.first(), isNot(contains('"path"')));
    });
  }

  group('a value that is off', () {
    /// Applies a screen with one [component] to a new surface of
    /// [catalogs]; throws when its catalog rejects it.
    void apply(
      List<CatalogImplementation> catalogs,
      Map<String, Object?> component,
    ) {
      final processor = MessageProcessor<ComponentImplementation>(
        catalogs: catalogs,
      );
      addTearDown(processor.dispose);
      processor.processMessages([
        {
          'version': '1.0',
          'createSurface': {'surfaceId': 's', 'catalogId': basicCatalogId},
        },
        {
          'version': '1.0',
          'updateComponents': {
            'surfaceId': 's',
            'components': inVitalLoopCatalog([
              {'id': 'root', ...component},
            ], customCatalogItems),
          },
        },
      ]);
    }

    final Map<String, Map<String, Object?>> offValues = {
      'an unknown icon name': {'component': 'IconBadge', 'name': 'rocket'},
      'a number as text': {'component': 'Text', 'text': 5},
      'an unknown text variant': {
        'component': 'Text',
        'text': 'Hi',
        'variant': 'title',
      },
      'a size written as text': {
        'component': 'IconBadge',
        'name': 'sun',
        'size': '48',
      },
      'a missing label': {
        'component': 'ChoicePicker',
        'options': <Object?>[],
        'value': <Object?>[],
        'displayStyle': 'pills',
      },
    };

    for (final MapEntry<String, Map<String, Object?>> entry
        in offValues.entries) {
      test('${entry.key} still draws the screen, as it always did', () {
        final List<CatalogImplementation> catalogs = vitalLoopCatalogs(
          customItems: customCatalogItems,
        );
        expect(() => apply(catalogs, entry.value), returnsNormally);
      });
    }

    test('the strict catalog, used to check the server\'s screens, rejects '
        'them', () {
      final List<CatalogImplementation> catalogs = vitalLoopCatalogs(
        customItems: customCatalogItems,
        strict: true,
      );
      expect(
        () => apply(catalogs, offValues['an unknown icon name']!),
        throwsA(isA<A2uiError>()),
      );
      expect(
        () => apply(catalogs, offValues['a number as text']!),
        throwsA(isA<A2uiError>()),
      );
    });

    test('a component of another type is still not this component', () {
      final Schema schema = customCatalogItems.first.renderedSchema;
      expect((schema.value['properties']! as Map)['component'], {
        'const': customCatalogItems.first.name,
      });
    });
  });

  group('where a component may sit', () {
    /// A screen whose root is a [parent] holding one BloodPressureInput.
    List<Map<String, Object?>> screen(String parent) => [
      {
        'version': '1.0',
        'createSurface': {'surfaceId': 's', 'catalogId': basicCatalogId},
      },
      {
        'version': '1.0',
        'updateComponents': {
          'surfaceId': 's',
          'components': [
            {
              'id': 'root',
              'component': parent,
              'children': ['bp'],
            },
            {
              'id': 'bp',
              'component': 'BloodPressureInput',
              '@catalogId': vitalLoopCatalogId,
              'systolic': {'@path': '/systolic'},
              'diastolic': {'@path': '/diastolic'},
            },
          ],
        },
      },
    ];

    test('the full-width cards say so in the catalog', () {
      final Map<String, Object?> document = vitalLoopCatalog(
        customItems: customCatalogItems,
      ).toJson();
      final components = document['components']! as Map<String, Object?>;
      for (final CatalogItem item in customCatalogItems) {
        final definition = components[item.name]! as Map<String, Object?>;
        if (item.name == 'IconBadge') {
          // Small enough to sit anywhere, also in a Row or a Button.
          expect(definition.containsKey('allowedParents'), isFalse);
        } else {
          expect(
            definition['allowedParents'],
            fullWidthParents,
            reason: item.name,
          );
          expect(item.implementation.allowedParents, fullWidthParents);
        }
      }
      // A component may be the root of a screen, as in its own example.
      expect(fullWidthParents, contains(surfaceParent));
    });

    test('a card in a Column is drawn; in a Row it is refused', () {
      final MessageProcessor<ComponentImplementation> inColumn =
          _strictProcessor();
      expect(() => inColumn.processMessages(screen('Column')), returnsNormally);

      final MessageProcessor<ComponentImplementation> inRow =
          _strictProcessor();
      expect(
        () => inRow.processMessages(screen('Row')),
        throwsA(
          isA<A2uiValidationError>().having(
            (e) => e.code,
            'code',
            'UNALLOWED_PARENT',
          ),
        ),
      );
    });

    test('the app reports a refused screen to the agent, without drawing '
        'it', () async {
      // As GenUiSession builds its processor: errors are reported.
      final processor = MessageProcessor<ComponentImplementation>(
        catalogs: vitalLoopCatalogs(customItems: customCatalogItems),
        defaultVersion: A2uiProtocolVersion.v1_0,
        reportErrorsOnly: true,
      );
      addTearDown(processor.dispose);
      final codes = <String>[];
      final Subscription sub = processor.model.onError.subscribe(
        (error) => codes.add(error.code),
      );
      addTearDown(sub.unsubscribe);

      processor.processMessages(screen('Row'));
      // The surface hands the error on after the message has been handled.
      await pumpEventQueue();

      expect(codes, ['UNALLOWED_PARENT']);
      expect(
        processor.model.getSurface('s')!.componentsModel.get('bp'),
        isNull,
      );
    });
  });

  group('which catalog a component comes from', () {
    /// A screen with one IconBadge, which names [catalogId] (or no catalog).
    List<Map<String, Object?>> screen(String? catalogId) => [
      {
        'version': '1.0',
        'createSurface': {'surfaceId': 's', 'catalogId': basicCatalogId},
      },
      {
        'version': '1.0',
        'updateComponents': {
          'surfaceId': 's',
          'components': [
            {
              'id': 'root',
              'component': 'IconBadge',
              '@catalogId': ?catalogId,
              'name': 'sun',
            },
          ],
        },
      },
    ];

    test('one of the app\'s components names VitalLoop\'s catalog', () {
      final MessageProcessor<ComponentImplementation> processor =
          _strictProcessor();
      processor.processMessages(screen(vitalLoopCatalogId));
      final ComponentModel root = processor.model
          .getSurface('s')!
          .componentsModel
          .get('root')!;
      expect(root.type, 'IconBadge');
      expect(root.catalog, vitalLoopCatalogId);
    });

    test('without it, the component is looked for in the basic catalog, '
        'which has none of that name', () {
      expect(
        () => _strictProcessor().processMessages(screen(null)),
        throwsA(isA<A2uiError>()),
      );
    });

    test('inVitalLoopCatalog names the catalog on the app\'s components '
        'only', () {
      final List<Map<String, Object?>> named = inVitalLoopCatalog([
        {'id': 'root', 'component': 'Row'},
        {'id': 'badge', 'component': 'IconBadge', 'name': 'sun'},
      ], customCatalogItems);
      expect(named[0].containsKey('@catalogId'), isFalse);
      expect(named[1]['@catalogId'], vitalLoopCatalogId);
    });
  });

  group('the server\'s screens', () {
    /// Every A2UI message of [flow]'s first screen, as the backend sends it.
    Future<List<Map<String, Object?>>> startScreen(String flow) async {
      final backend = FakeBackend(flow);
      addTearDown(backend.dispose);
      final messages = <Map<String, Object?>>[];
      backend.incomingMessages.listen(messages.add);
      await backend.sendRequest(const TransportRequest.text('start'));
      await pumpEventQueue();
      return messages;
    }

    for (final HealthTrackingOption option in HealthTrackingOption.values) {
      final String flow = option.flow.name;
      test('$flow: the first screen passes the strict v1.0 checks', () async {
        final List<Map<String, Object?>> messages = await startScreen(flow);
        expect(messages, isNotEmpty);
        // Throws on a v0.9 message, an unknown component, a property that
        // breaks its schema, or a child that doesn't exist.
        _strictProcessor().processMessages([
          for (final Map<String, Object?> message in messages)
            // A first screen may clear surfaces of an earlier run.
            if (!message.containsKey('deleteSurface')) message,
        ]);
      });

      test('$flow: the theme travels in metadata.extensions', () async {
        final MessageProcessor<ComponentImplementation> processor =
            _strictProcessor();
        for (final Map<String, Object?> message in await startScreen(flow)) {
          if (message case {
            'createSurface': final Map<Object?, Object?> create,
          }) {
            // v1.0 has no "theme" in createSurface.
            expect(create.containsKey('theme'), isFalse);
            processor.processMessages(message);
            final SurfaceModel<ComponentImplementation> surface = processor
                .model
                .getSurface(create['surfaceId']! as String)!;
            final Map<String, Object?>? theme = SurfaceTheme.themeOf(surface);
            expect(theme, isNotNull);
            expect(theme!['fontFamily'], 'Open Sans');
            expect(
              parseHexColor((theme['colors']! as Map)['primary']),
              const Color(0xFF2C4A3E),
            );
          }
        }
      });
    }
  });
}
